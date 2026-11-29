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
ORDER = ("kpi_contexts", "kpi_sales", "kpi_sessions", "kpi_nps", "kpi_products", "kpi_ranking")


def render(path):
    sql = Environment().from_string(path.read_text(encoding="utf-8")).render(
        ref=lambda name: f'"{name}"')
    return transpile(sql, read="bigquery", write="duckdb", unsupported_level="RAISE")[0]


def build(con, seed_path):
    con.execute(f"""
        create or replace table kpi_context_catalog as
        select * from read_csv('{seed_path}', header=true, all_varchar=true)
    """)
    con.execute("""
        create or replace table kpi_context_catalog as
        select context_id, cast(orden as bigint) as orden, label, periodo, canal, provincia,
               cast(start_date as date) as start_date, cast(end_date as date) as end_date,
               channels, provinces, products, cast(top_n as bigint) as top_n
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
                self.assertEqual(len(sales), 1)
                self.assertEqual((sales[0]["pedidos"], sales[0]["ticket_promedio_ars"]), (0, None))
                self.assertEqual(rows(con, "ranking", empty), [])
                ranking = rows(con, "ranking", catalog[1].context.context_id)
                self.assertTrue(ranking)
                self.assertTrue(all(r["posicion"] == 1 for r in ranking))


if __name__ == "__main__":
    unittest.main()
