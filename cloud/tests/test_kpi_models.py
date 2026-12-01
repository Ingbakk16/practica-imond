"""Paridad offline de los modelos dbt kpi_* con el cálculo local por contexto."""
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sys
import tempfile
import unittest

import duckdb
from jinja2 import Environment
from sqlglot import transpile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from calculate_metrics import FAMILIES, calculate, load_exports
from export_catalog import SEED_PATH, load_catalog, write_seed

MODELS = ROOT / "dbt" / "models" / "kpis"
ORDER = ("kpi_covered_days", "kpi_contexts", "kpi_months", "kpi_sales", "kpi_sessions",
         "kpi_nps", "kpi_products", "kpi_ranking", "kpi_publication")


def render(path):
    sql = Environment().from_string(path.read_text(encoding="utf-8")).render(
        ref=lambda name: f'"{name}"', source=lambda _schema, name: f'"{name}"')
    return transpile(sql, read="bigquery", write="duckdb", unsupported_level="RAISE")[0]


def create_ops(con):
    """Tablas de control de lotes (vacías: dw/ solo tiene el histórico)."""
    con.execute("""create table if not exists daily_batches
        (batch_id varchar, fingerprint varchar, manifest varchar, status varchar)""")
    con.execute("""create table if not exists daily_validations
        (batch_id varchar, fingerprint varchar, validated_at timestamp)""")


def build(con, seed_path):
    create_ops(con)
    con.execute(f"""
        create or replace table kpi_context_catalog as
        select * from read_csv('{seed_path}', header=true, all_varchar=true)
    """)
    con.execute("""
        create or replace table kpi_context_catalog as
        select context_id, cast(orden as bigint) as orden, label, periodo, canal, provincia,
               cast(start_date as date) as start_date, cast(nullif(end_date, '') as date) as end_date,
               channels, provinces, products, cast(top_n as bigint) as top_n,
               cast(visible as boolean) as visible
        from kpi_context_catalog
    """)
    for name in ORDER:
        con.execute(f'create or replace table "{name}" as {render(MODELS / f"{name}.sql")}')


def rows(con, family, context_id):
    cursor = con.execute(f'select * exclude (context_id) from "kpi_{family}" where context_id = ?',
                         [context_id])
    columns = [c[0] for c in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def key(row):
    return tuple(str(row.get(k)) for k in ("level", "month_start", "province", "product_id",
                                            "posicion"))


def assert_parity(test, con, catalog):
    for entry in catalog:
        expected = calculate(con, entry.context)
        for family in FAMILIES:
            with test.subTest(label=entry.label, family=family):
                actual = sorted(rows(con, family, entry.context.context_id), key=key)
                local = sorted(expected[family], key=key)
                test.assertEqual(len(actual), len(local))
                for remote, row in zip(actual, local):
                    test.assertEqual(set(remote), set(row))
                    for column, value in row.items():
                        if isinstance(value, float):
                            test.assertAlmostEqual(remote[column], value, delta=1e-8)
                        else:
                            test.assertEqual(remote[column], value, f"{family}.{column}")


class KpiModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")
        cls.catalog = load_catalog(ROOT / "metrics" / "contextos.json")
        build(cls.con, SEED_PATH)
        cls.contracts = Environment().from_string(
            (ROOT / "dbt" / "tests" / "kpi_contracts.sql").read_text(encoding="utf-8")
        ).render(ref=lambda name: f'"{name}"')
        cls.contracts = transpile(cls.contracts, read="bigquery", write="duckdb")[0]

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_every_catalog_context_matches_local_calculation(self):
        assert_parity(self, self.con, self.catalog)

    def test_historical_references(self):
        context_id = self.catalog[0].context.context_id
        sales = next(r for r in rows(self.con, "sales", context_id) if r["level"] == "total")
        self.assertEqual((sales["ventas_ars"], sales["pedidos"]), (Decimal("382410636.00"), 10998))
        sessions = next(r for r in rows(self.con, "sessions", context_id) if r["level"] == "total")
        self.assertEqual((sessions["usuarios_identificados_activos"], sessions["usuarios_activos"]),
                         (3077, 73828))

    def test_contracts_pass_and_detect_missing_total(self):
        self.assertEqual(self.con.execute(self.contracts).fetchall(), [])
        self.con.execute("begin transaction")
        try:
            self.con.execute("delete from kpi_nps where level = 'total' and context_id = ?",
                             [self.catalog[0].context.context_id])
            failures = self.con.execute(self.contracts).fetchall()
            self.assertIn(("missing_or_duplicated_total", "nps", self.catalog[0].context.context_id),
                          failures)
        finally:
            self.con.execute("rollback")

    def test_empty_context_product_filter_and_highlight(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            path.write_text(json.dumps({"contract_version": 1, "contexts": [
                {"label": "Vacío", "start": "2023-01-01", "end": "2023-12-31"},
                {"label": "Enero BA+CBA producto 2", "start": "2024-01-15", "end": "2024-02-10",
                 "channels": ["ONLINE"], "provinces": ["BA", "CBA"], "products": [2],
                 "top_n": 1},
            ]}), encoding="utf-8")
            catalog = load_catalog(path)
            seed = Path(tmp) / "seed.csv"
            write_seed(catalog, seed)
            with duckdb.connect(":memory:") as con:
                load_exports(con, ROOT / "dw")
                build(con, seed)
                assert_parity(self, con, catalog)
                empty = catalog[0].context.context_id
                sales = rows(con, "sales", empty)
                total = [r for r in sales if r["level"] == "total"]
                self.assertEqual([(r["pedidos"], r["ticket_promedio_ars"]) for r in total], [(0, None)])
                months = [r for r in sales if r["level"] == "month"]
                self.assertEqual(len(months), 12, "2023 queda fuera de la cobertura: 12 meses")
                self.assertTrue(all(r["cobertura"] == "sin datos" and r["pedidos"] is None
                                    and r["ventas_ars"] is None for r in months),
                                "meses sin cobertura: NULL, no cero")
                self.assertEqual(rows(con, "ranking", empty), [])
                ranking = rows(con, "ranking", catalog[1].context.context_id)
                self.assertTrue(ranking)
                self.assertTrue(all(r["posicion"] == 1 for r in ranking))


def render_test(name):
    sql = Environment().from_string((ROOT / "dbt" / "tests" / f"{name}.sql").read_text(encoding="utf-8")
                                    ).render(ref=lambda table: f'"{table}"')
    return transpile(sql, read="bigquery", write="duckdb")[0]


BATCH_DAY = date(2026, 11, 9)


def label_rows(con, label, family, level="total"):
    context_id = con.execute("select context_id from kpi_contexts where label = ?", [label]).fetchone()[0]
    return [r for r in rows(con, family, context_id) if r["level"] == level]


class BatchImpactTests(unittest.TestCase):
    """Efecto de un lote diario 2026 sobre los KPI, sin BigQuery: copia de dw/ en DuckDB."""

    ALL = "Histórico · Todos los canales · Todas las provincias"
    Y2026 = "2026 · Todos los canales · Todas las provincias"
    FIXED = ("Corte original · Todos los canales · Todas las provincias",
             "2024 · Todos los canales · Todas las provincias",
             "2025 · Todos los canales · Todas las provincias",
             "Corte original · ONLINE · Todas las provincias")

    def setUp(self):
        self.con = duckdb.connect(":memory:")
        load_exports(self.con, ROOT / "dw")
        for table in ("fact_sales_order", "fact_sales_order_item", "fact_web_session"):
            self.con.execute(f'create table "{table}_copy" as select * from "{table}"')
            self.con.execute(f'drop view "{table}"')
            self.con.execute(f'alter table "{table}_copy" rename to "{table}"')
        create_ops(self.con)
        build(self.con, SEED_PATH)
        self.baseline = self.snapshot()

    def tearDown(self):
        self.con.close()

    def snapshot(self):
        return {label: {family: label_rows(self.con, label, family)
                        for family in ("sales", "sessions", "nps", "products")}
                for label in (self.ALL, self.Y2026, *self.FIXED)}

    def load_batch(self, fingerprint="f1", validation=("f1",)):
        """Copia 3 pedidos y 2 sesiones históricas al día del lote, como hace la carga diaria."""
        offset = 20_000_000_000
        self.con.execute(f"""insert into fact_sales_order
            select * replace (order_id + {offset} as order_id, 20261109 as date_key,
                              date '{BATCH_DAY}' + cast(order_date as time) as order_date)
            from fact_sales_order where es_venta order by order_id limit 3""")
        self.con.execute(f"""insert into fact_sales_order_item
            select * replace (order_item_id + {offset} as order_item_id, order_id + {offset} as order_id,
                              20261109 as date_key)
            from fact_sales_order_item where order_id + {offset} in (select order_id from fact_sales_order)""")
        self.con.execute(f"""insert into fact_web_session
            select * replace (session_id + {offset} as session_id, 20261109 as date_key,
                              date '{BATCH_DAY}' + cast(started_at as time) as started_at,
                              date '{BATCH_DAY}' + cast(started_at as time) + (ended_at - started_at) as ended_at)
            from fact_web_session order by session_id limit 2""")
        self.con.execute("insert into daily_batches values (?, ?, '{}', 'complete')",
                         [str(BATCH_DAY), fingerprint])
        for value in validation:
            self.con.execute("insert into daily_validations values (?, ?, current_timestamp)",
                             [str(BATCH_DAY), value])
        build(self.con, SEED_PATH)
        batch = self.con.execute(f"""select count(*), sum(venta_neta) from fact_sales_order
            where order_id >= {offset} and es_venta""").fetchone()
        return batch

    def assert_unchanged(self, labels):
        after = self.snapshot()
        for label in labels:
            self.assertEqual(after[label], self.baseline[label], label)

    def test_validated_batch_moves_historico_and_2026_only(self):
        pedidos, ventas = self.load_batch()
        self.assertEqual(pedidos, 3)
        before, after = self.baseline, self.snapshot()
        for label in (self.ALL, self.Y2026):
            old, new = before[label]["sales"][0], after[label]["sales"][0]
            self.assertEqual(new["pedidos"] - old["pedidos"], pedidos, label)
            self.assertEqual(new["ventas_ars"] - old["ventas_ars"], ventas, label)
        self.assert_unchanged(self.FIXED)  # 2024, 2025 y el corte original no se mueven
        # Ticket: se recalcula sobre la población, no se promedian tickets.
        total = after[self.ALL]["sales"][0]
        self.assertAlmostEqual(total["ticket_promedio_ars"],
                               float(total["ventas_ars"]) / total["pedidos"], delta=1e-8)
        # NPS: los lotes no traen encuestas; Histórico igual y 2026 vacío, no cero.
        self.assertEqual(after[self.ALL]["nps"], before[self.ALL]["nps"])
        nps_2026 = after[self.Y2026]["nps"][0]
        self.assertEqual((nps_2026["respuestas"], nps_2026["nps"]), (0, None))
        self.assertEqual(after[self.ALL]["sessions"][0]["sesiones"]
                         - before[self.ALL]["sessions"][0]["sesiones"], 2)
        # Cobertura: nov 2026 parcial (1 de 30 días), oct 2025–oct 2026 sin datos.
        months = {str(r["month_start"]): r for r in label_rows(self.con, self.ALL, "sales", "month")}
        self.assertEqual(months["2026-11-01"]["cobertura"], "parcial")
        gap = [m for m, r in months.items() if r["cobertura"] == "sin datos"]
        self.assertEqual((min(gap), max(gap), len(gap)), ("2025-10-01", "2026-10-01", 13))
        self.assertTrue(all(months[m]["pedidos"] is None for m in gap))
        datos = self.con.execute("select distinct datos_hasta from kpi_contexts").fetchall()
        self.assertEqual(datos, [(BATCH_DAY,)])
        for test in ("kpi_contracts", "kpi_batch_increment"):
            self.assertEqual(self.con.execute(render_test(test)).fetchall(), [], test)

    def test_unvalidated_or_changed_batch_is_not_published(self):
        for case in ({"validation": ()}, {"validation": ("otra",)}):
            with self.subTest(**case):
                self.tearDown()
                self.setUp()
                self.load_batch(**case)
                self.assert_unchanged((self.ALL, self.Y2026, *self.FIXED))
                self.assertEqual(self.con.execute("select distinct datos_hasta from kpi_contexts").fetchall(),
                                 [(date(2025, 9, 30),)])

    def test_duplicate_validation_does_not_double_the_batch(self):
        self.load_batch(validation=("f1", "f1"))
        once = self.snapshot()
        self.tearDown()
        self.setUp()
        self.load_batch()
        self.assertEqual(once, self.snapshot())


if __name__ == "__main__":
    unittest.main()
