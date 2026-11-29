import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

import duckdb

from calculate_metrics import Context, ROOT, calculate, export_results, load_exports
from run_sql import create_raw_views


def total(results, family):
    return next(row for row in results[family] if row["level"] == "total")


def context(**kwargs):
    return Context(date(2024, 1, 1), date(2024, 2, 29), **kwargs)


class MetricEdgeTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.execute("""
            create table dim_channel(channel_key integer, code varchar);
            insert into dim_channel values (1, 'ONLINE'), (2, 'OFFLINE');
            create table dim_province(province_key integer, code varchar);
            insert into dim_province values (1, 'BA'), (2, 'CBA');
            create table dim_product(product_key integer, product_id integer, name varchar);
            insert into dim_product values (1, 10, 'A'), (2, 20, 'B'), (3, 30, 'Unsold');
            create table fact_sales_order(
                order_id bigint, order_date timestamp, channel_key integer,
                province_key integer, customer_key integer, es_venta boolean,
                venta_neta decimal(18,2)
            );
            insert into fact_sales_order values
                (1, '2024-01-31 23:59:59', 1, 1, 7, true, 121),
                (2, '2024-02-01', 2, 2, 7, true, 242),
                (3, '2024-02-29 23:59:59', 1, 2, 8, true, 363),
                (4, '2024-01-10', 1, 1, 9, false, 0);
            create table fact_sales_order_item(
                order_id bigint, product_key integer, es_venta boolean,
                quantity bigint, venta_neta decimal(18,2)
            );
            insert into fact_sales_order_item values
                (1, 1, true, 1, 50), (1, 2, true, 1, 50),
                (2, 1, true, 2, 200), (3, 2, true, 3, 300),
                (4, 3, false, 1, 0);
            create table fact_web_session(
                started_at timestamp, customer_key integer, duration_seconds bigint
            );
            insert into fact_web_session values
                ('2024-01-02', 7, 10), ('2024-02-02', 7, 30),
                ('2024-02-03', -1, null), ('2024-02-04', -1, 0);
            create table fact_nps_response(
                responded_at timestamp, channel_key integer, score integer
            );
            insert into fact_nps_response values
                ('2024-01-01', 1, 10),
                ('2024-02-01', 1, 0), ('2024-02-02', 2, 7),
                ('2024-02-29 23:59:59', 2, 9);
        """)

    def test_distincts_are_not_summed_and_order_totals_are_not_duplicated(self):
        result = calculate(self.con, context())
        sales = total(result, "sales")
        self.assertEqual(sales["pedidos"], 3)
        self.assertEqual(sales["ventas_ars"], Decimal("726.00"))
        self.assertEqual(sales["clientes_compradores"], 2)
        self.assertEqual(sales["ticket_promedio_ars"], 242)
        self.assertEqual(total(result, "sessions")["usuarios_identificados_activos"], 1)
        monthly = [r for r in result["sales"] if r["level"] == "month"]
        self.assertEqual(sum(r["clientes_compradores"] for r in monthly), 3)
        self.assertEqual(total(result, "products")["ventas_producto_ars"], Decimal("600"))

    def test_nps_recalculates_population_instead_of_averaging_months(self):
        result = calculate(self.con, context())
        nps = total(result, "nps")
        self.assertEqual(nps["respuestas"], 4)
        self.assertEqual((nps["promotores"], nps["pasivos"], nps["detractores"]), (2, 1, 1))
        self.assertEqual(nps["nps"], 25)
        monthly = [r["nps"] for r in result["nps"] if r["level"] == "month"]
        self.assertNotAlmostEqual(sum(monthly) / len(monthly), nps["nps"])

    def test_anonymous_sessions_and_null_duration(self):
        sessions = total(calculate(self.con, context()), "sessions")
        self.assertEqual(sessions["sesiones"], 4)
        self.assertEqual(sessions["sesiones_anonimas"], 2)
        # Consigna: un cliente identificado (7, dos sesiones) + dos sesiones anónimas.
        self.assertEqual(sessions["usuarios_activos"], 3)
        self.assertEqual(sessions["sesiones_con_duracion"], 3)
        self.assertAlmostEqual(sessions["duracion_media_segundos"], 40 / 3)

    def test_empty_population_preserves_null_ratios(self):
        result = calculate(self.con, Context(date(2023, 1, 1), date(2023, 1, 31)))
        self.assertEqual(total(result, "sales")["pedidos"], 0)
        self.assertEqual(total(result, "sales")["ventas_ars"], 0)
        self.assertIsNone(total(result, "sales")["ticket_promedio_ars"])
        self.assertIsNone(total(result, "nps")["nps"])
        self.assertIsNone(total(result, "sessions")["duracion_media_segundos"])
        self.assertEqual(total(result, "sessions")["usuarios_activos"], 0)
        self.assertEqual(result["ranking"], [])

    def test_only_anonymous_sessions_without_closures(self):
        result = calculate(self.con, Context(date(2024, 2, 3), date(2024, 2, 3)))
        sessions = total(result, "sessions")
        self.assertEqual(sessions["usuarios_identificados_activos"], 0)
        self.assertEqual(sessions["sesiones_anonimas"], 1)
        self.assertEqual(sessions["usuarios_activos"], 1)
        self.assertIsNone(sessions["duracion_media_segundos"])

    def test_filter_matrix_and_product_selection_do_not_change_order_sales(self):
        base = calculate(self.con, context())
        filtered = calculate(self.con, context(
            channels=("ONLINE",), provinces=("BA",), products=(20,)
        ))
        self.assertEqual(total(filtered, "sales")["ventas_ars"], Decimal("121"))
        self.assertEqual(total(filtered, "products")["ventas_producto_ars"], Decimal("50"))
        self.assertEqual(total(filtered, "sessions"), total(base, "sessions"))
        self.assertEqual(total(filtered, "nps")["respuestas"], 2)
        no_product = calculate(self.con, context(channels=("ONLINE",), provinces=("BA",)))
        self.assertEqual(filtered["sales"], no_product["sales"])
        self.assertEqual(filtered["nps"], no_product["nps"])

    def test_union_of_filters_is_recomputed_from_facts(self):
        base = calculate(self.con, context())
        union = calculate(self.con, context(
            channels=("OFFLINE", "ONLINE"), provinces=("CBA", "BA")
        ))
        self.assertEqual(union, base)
        self.assertEqual(total(union, "sales")["clientes_compradores"], 2)

    def test_rank_ties_are_stable_top_n_excludes_unsold_products(self):
        january = Context(date(2024, 1, 1), date(2024, 1, 31), products=(20,), top_n=1)
        rows = calculate(self.con, january)["ranking"]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["product_id"], rows[0]["posicion"]), (10, 1))
        self.assertFalse(rows[0]["destacado"])
        rows = calculate(self.con, context())["ranking"]
        self.assertNotIn(30, [r["product_id"] for r in rows])

    def test_rank_recalculates_with_province_and_year_month(self):
        all_rows = calculate(self.con, context())["ranking"]
        self.assertEqual([r["product_id"] for r in all_rows if r["posicion"] == 1], [10, 20])
        filtered = calculate(self.con, context(provinces=("BA",)))["ranking"]
        self.assertEqual(len(filtered), 2)
        self.assertTrue(all(r["month_start"] == date(2024, 1, 1) for r in filtered))

    def test_inclusive_dates_use_business_date_for_each_family(self):
        result = calculate(self.con, Context(date(2024, 2, 29), date(2024, 2, 29)))
        self.assertEqual(total(result, "sales")["pedidos"], 1)
        self.assertEqual(total(result, "nps")["respuestas"], 1)
        self.assertEqual(total(result, "sessions")["sesiones"], 0)

    def test_rank_keeps_same_month_in_different_years_separate(self):
        self.con.execute("""
            insert into fact_sales_order values
                (5, '2025-01-01', 1, 1, 7, true, 121);
            insert into fact_sales_order_item values (5, 2, true, 1, 100);
        """)
        result = calculate(self.con, Context(date(2024, 1, 1), date(2025, 1, 31)))
        winners = [(r["month_start"], r["product_id"])
                   for r in result["ranking"] if r["posicion"] == 1]
        self.assertEqual(winners, [(date(2024, 1, 1), 10), (date(2024, 2, 1), 20),
                                   (date(2025, 1, 1), 20)])

    def test_unknown_or_injection_filters_are_rejected(self):
        for args in ({"channels": ("UNKNOWN",)}, {"provinces": ("'; drop table dim_channel;--",)},
                     {"products": (999,)}):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "desconocido"):
                calculate(self.con, context(**args))
        self.assertEqual(self.con.execute("select count(*) from dim_channel").fetchone()[0], 2)

    def test_context_is_normalized_and_validated(self):
        a = context(channels=("ONLINE", "OFFLINE", "ONLINE"))
        b = context(channels=("OFFLINE", "ONLINE"))
        self.assertEqual(a.context_id, b.context_id)
        self.assertNotEqual(a.context_id, context().context_id)
        with self.assertRaises(ValueError):
            Context(date(2024, 2, 1), date(2024, 1, 1))
        for n in (0, 101):
            with self.assertRaises(ValueError):
                context(top_n=n)


class HistoricalMetricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")
        create_raw_views(cls.con)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_full_historical_references(self):
        result = calculate(self.con, Context(date(2024, 1, 1), date(2025, 9, 30)))
        self.assertEqual(total(result, "sales")["ventas_ars"], Decimal("382410636.00"))
        self.assertEqual(total(result, "sales")["pedidos"], 10998)
        self.assertAlmostEqual(total(result, "sales")["ticket_promedio_ars"], 34770.93, places=2)
        self.assertEqual(total(result, "products")["ventas_producto_ars"], Decimal("309891600.00"))
        self.assertEqual(total(result, "sessions")["usuarios_identificados_activos"], 3077)
        self.assertEqual(total(result, "sessions")["sesiones_anonimas"], 70751)
        self.assertEqual(total(result, "sessions")["usuarios_activos"], 73828)
        self.assertEqual(total(result, "nps")["respuestas"], 3083)
        self.assertEqual(round(total(result, "nps")["nps"], 1), 30.0)

    def test_current_warehouse_sql_matches_exported_snapshot(self):
        ctx = Context(date(2024, 1, 1), date(2025, 9, 30))
        with duckdb.connect(":memory:") as warehouse:
            create_raw_views(warehouse)
            for name in ("01_dimensiones.sql", "02_hechos.sql", "03_consultas.sql"):
                warehouse.execute((ROOT / "sql" / name).read_text())
            self.assertEqual(calculate(warehouse, ctx), calculate(self.con, ctx))

    def test_january_and_multifilters_reconcile_to_raw(self):
        for channels, provinces in (((), ()), (("ONLINE",), ("BA", "CBA")),
                                    (("ONLINE", "OFFLINE"), ("BA", "SF"))):
            with self.subTest(channels=channels, provinces=provinces):
                ctx = Context(date(2024, 1, 1), date(2024, 1, 31), channels, provinces)
                result = calculate(self.con, ctx)
                expected = self.con.execute("""
                    select count(*), sum(cast(o.total_amount as decimal(18,2))),
                           count(distinct o.customer_id)
                    from raw.sales_order o
                    join raw.channel ch using(channel_id)
                    join raw.address a on a.address_id = o.shipping_address_id
                    join raw.province p using(province_id)
                    where o.status in ('PAID', 'FULFILLED')
                      and cast(o.order_date as date) between $start_date and $end_date
                      and (len($channels) = 0 or list_contains($channels, ch.code))
                      and (len($provinces) = 0 or list_contains($provinces, p.code))
                """, {k: v for k, v in ctx.parameters().items()
                      if k in ("start_date", "end_date", "channels", "provinces")}).fetchone()
                sales = total(result, "sales")
                self.assertEqual((sales["pedidos"], sales["ventas_ars"],
                                  sales["clientes_compradores"]), expected)
                self.assertAlmostEqual(sales["ticket_promedio_ars"], float(expected[1]) / expected[0])

    def test_january_digital_and_products_reconcile_to_raw(self):
        ctx = Context(date(2024, 1, 1), date(2024, 1, 31))
        result = calculate(self.con, ctx)
        sessions = self.con.execute("""
            select count(*), count(distinct customer_id),
                   count(*) filter(where customer_id is null),
                   avg(date_diff('second', started_at, ended_at))
            from raw.web_session where cast(started_at as date)
            between date '2024-01-01' and date '2024-01-31'
        """).fetchone()
        s = total(result, "sessions")
        self.assertEqual((s["sesiones"], s["usuarios_identificados_activos"],
                          s["sesiones_anonimas"]), sessions[:3])
        self.assertAlmostEqual(s["duracion_media_segundos"], sessions[3])
        expected_nps = self.con.execute("""
            select count(*), 100.0 * (count(*) filter(where score >= 9)
                - count(*) filter(where score <= 6)) / count(*)
            from raw.nps_response where cast(responded_at as date)
            between date '2024-01-01' and date '2024-01-31'
        """).fetchone()
        n = total(result, "nps")
        self.assertEqual((n["respuestas"], n["nps"]), expected_nps)
        expected_products = self.con.execute("""
            select sum(cast(i.line_total as decimal(18,2))), sum(i.quantity)
            from raw.sales_order_item i join raw.sales_order o using(order_id)
            where o.status in ('PAID', 'FULFILLED') and cast(o.order_date as date)
            between date '2024-01-01' and date '2024-01-31'
        """).fetchone()
        p = total(result, "products")
        self.assertEqual((p["ventas_producto_ars"], p["unidades_vendidas"]), expected_products)

    def test_filtered_ranking_reconciles_to_raw_and_product_only_highlights(self):
        ctx = Context(date(2024, 1, 15), date(2024, 2, 10),
                      channels=("ONLINE",), provinces=("BA", "CBA"), products=(2,), top_n=1)
        result = calculate(self.con, ctx)
        expected = self.con.execute("""
            with sales as (
                select date_trunc('month', o.order_date)::date as month_start,
                       i.product_id, sum(cast(i.line_total as decimal(18,2))) as amount
                from raw.sales_order_item i join raw.sales_order o using(order_id)
                join raw.channel ch using(channel_id)
                join raw.address a on a.address_id = o.shipping_address_id
                join raw.province p using(province_id)
                where o.status in ('PAID', 'FULFILLED')
                  and cast(o.order_date as date) between date '2024-01-15' and date '2024-02-10'
                  and ch.code = 'ONLINE' and p.code in ('BA', 'CBA')
                group by 1, 2
            )
            select month_start, product_id, amount from sales
            qualify row_number() over(partition by month_start order by amount desc, product_id) = 1
            order by month_start
        """).fetchall()
        self.assertEqual([(r["month_start"], r["product_id"], r["ventas_producto_ars"])
                          for r in result["ranking"]], expected)
        self.assertTrue(all(r["destacado"] == (r["product_id"] == 2)
                            for r in result["ranking"]))

    def test_export_is_traceable_preserves_null_and_refuses_overwrite(self):
        ctx = Context(date(2023, 1, 1), date(2023, 1, 31))
        result = calculate(self.con, ctx)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "result"
            export_results(result, ctx, ROOT / "dw", out)
            manifest = json.loads((out / "context.json").read_text())
            self.assertEqual(manifest["context_id"], ctx.context_id)
            self.assertEqual(len(manifest["source_files_sha256"]), 7)
            with (out / "sales.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["ticket_promedio_ars"], "")
            self.assertEqual(rows[0]["snapshot_id"], manifest["snapshot_id"])
            self.assertEqual(len((out / "ranking.csv").read_text().splitlines()), 1)
            with self.assertRaisesRegex(ValueError, "sobrescriben"):
                export_results(result, ctx, ROOT / "dw", out)

    def test_export_protects_source_directories(self):
        ctx = context()
        result = calculate(self.con, ctx)
        for out in (ROOT / "raw", ROOT / "raw" / "metrics", ROOT / "dw", ROOT):
            with self.subTest(out=out), self.assertRaisesRegex(ValueError, "solaparse"):
                export_results(result, ctx, ROOT / "dw", out)

    def test_missing_source_file_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect(":memory:") as con:
            with self.assertRaisesRegex(ValueError, "Falta"):
                load_exports(con, Path(tmp))


if __name__ == "__main__":
    unittest.main()
