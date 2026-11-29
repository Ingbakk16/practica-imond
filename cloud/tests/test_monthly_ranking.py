"""Comprueba el ranking BigQuery sin credenciales ni consultas remotas."""
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import MagicMock, patch

import duckdb
from sqlglot import exp, parse_one, transpile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT))
from calculate_metrics import Context, load_exports
from ranking_mensual import main, query_parameters, query_ranking, ranking_queries


def execute_query(con, sql, context, bigquery=False):
    if bigquery:
        for name in ("fact_sales_order_item", "fact_sales_order", "dim_channel",
                     "dim_province", "dim_product"):
            sql = sql.replace(f"`demo-project.ecobottle_analytics.{name}`", f"`{name}`")
        sql = transpile(sql, read="bigquery", write="duckdb", unsupported_level="RAISE")[0]
    names = set(re.findall(r"\$([a-z_]+)", sql))
    cursor = con.execute(sql, {k: v for k, v in context.parameters().items() if k in names})
    columns = [c[0] for c in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def assert_parity(test, con, context):
    local = execute_query(con, (ROOT / "metrics/ranking.sql").read_text(), context)
    remote = execute_query(con, ranking_queries("demo-project")["ranking"], context, bigquery=True)
    test.assertEqual(remote, local)
    return remote


class HistoricalRankingParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_historical_and_filtered_contexts_match_local(self):
        contexts = [
            Context(date(2024, 1, 1), date(2025, 9, 30)),
            Context(date(2024, 1, 1), date(2024, 1, 31)),
            Context(date(2024, 1, 15), date(2024, 2, 10),
                    channels=("ONLINE",), provinces=("BA", "CBA"), products=(2,), top_n=1),
            Context(date(2024, 1, 1), date(2025, 1, 31),
                    channels=("ONLINE", "OFFLINE"), provinces=("SF", "BA")),
            Context(date(2024, 2, 29), date(2024, 2, 29), top_n=1),
            Context(date(2023, 1, 1), date(2023, 12, 31)),
        ]
        for context in contexts:
            with self.subTest(context=context):
                assert_parity(self, self.con, context)

    def test_january_reference_is_exact(self):
        rows = assert_parity(self, self.con, Context(date(2024, 1, 1), date(2024, 1, 31)))
        self.assertEqual([(r["product_id"], r["ventas_producto_ars"], r["posicion"]) for r in rows],
                         [(2, Decimal("7706250"), 1), (1, Decimal("5236200"), 2)])

    def test_filter_validation_accepts_empty_and_valid_arrays(self):
        sql = ranking_queries("demo-project")["validate_filters"]
        for values in ({}, {"channels": ("ONLINE", "OFFLINE"), "provinces": ("BA", "CBA"),
                           "products": (1, 2)}):
            ctx = Context(date(2024, 1, 1), date(2024, 1, 31), **values)
            self.assertEqual(execute_query(self.con, sql, ctx, bigquery=True), [])

    def test_filter_validation_rejects_unknown_and_sql_injection_as_values(self):
        ctx = Context(date(2024, 1, 1), date(2024, 1, 31),
                      channels=("'; drop table dim_channel;--",), provinces=("UNKNOWN",),
                      products=(999,))
        rows = execute_query(self.con, ranking_queries("demo-project")["validate_filters"],
                             ctx, bigquery=True)
        self.assertEqual([(r["filter_name"], r["value"]) for r in rows],
                         [("channel", "'; drop table dim_channel;--"), ("product", "999"),
                          ("province", "UNKNOWN")])
        self.assertEqual(self.con.execute("select count(*) from dim_channel").fetchone()[0], 2)


class SyntheticRankingParityTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.execute("""
            create table dim_channel as
                select * from (values (1, 'ONLINE'), (2, 'OFFLINE')) t(channel_key, code);
            create table dim_province as
                select * from (values (1, 'BA'), (2, 'CBA')) t(province_key, code);
            create table dim_product as select * from
                (values (1, 10, 'Same name'), (2, 20, 'Same name'), (3, 30, 'Unsold'))
                t(product_key, product_id, name);
            create table fact_sales_order as select * from (values
                (1, timestamp '2024-01-31 23:59:59', 1, 1, true),
                (2, timestamp '2024-01-15', 2, 2, true),
                (3, timestamp '2025-01-01', 1, 1, true),
                (4, timestamp '2024-01-01', 1, 1, false))
                t(order_id, order_date, channel_key, province_key, es_venta);
            create table fact_sales_order_item(
                order_id integer, product_key integer, es_venta boolean,
                quantity integer, venta_neta decimal(18,2));
            insert into fact_sales_order_item values
                (1, 1, true, 1, 50), (1, 2, true, 1, 80),
                (2, 1, true, 2, 100), (2, 2, true, 1, 10),
                (3, 2, true, 1, 50), (4, 3, false, 1, 0);
        """)

    def test_filter_union_recomputes_competition_before_top_n(self):
        for provinces, winner in ((("BA",), 20), (("CBA",), 10), (("BA", "CBA"), 10)):
            ctx = Context(date(2024, 1, 1), date(2024, 1, 31),
                          provinces=provinces, products=(20,), top_n=1)
            rows = assert_parity(self, self.con, ctx)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["product_id"], winner)
            self.assertEqual(rows[0]["destacado"], winner == 20)

    def test_tie_uses_id_not_name_and_product_does_not_remove_competitors(self):
        self.con.execute("update fact_sales_order_item set venta_neta = 50 where order_id = 1")
        ctx = Context(date(2024, 1, 31), date(2024, 1, 31), products=(20,), top_n=1)
        rows = assert_parity(self, self.con, ctx)
        self.assertEqual([(r["product_id"], r["posicion"]) for r in rows], [(10, 1)])
        self.assertFalse(rows[0]["destacado"])

    def test_year_month_separation_and_unsold_products(self):
        ctx = Context(date(2024, 1, 1), date(2025, 1, 31))
        rows = assert_parity(self, self.con, ctx)
        self.assertEqual(len(rows), 3)
        self.assertEqual([(r["month_start"], r["product_id"]) for r in rows if r["posicion"] == 1],
                         [(date(2024, 1, 1), 10), (date(2025, 1, 1), 20)])
        self.assertNotIn(30, [r["product_id"] for r in rows])

    def test_channel_partial_month_and_empty_period(self):
        ctx = Context(date(2024, 1, 31), date(2024, 1, 31), channels=("ONLINE",))
        rows = assert_parity(self, self.con, ctx)
        self.assertEqual([r["product_id"] for r in rows], [20, 10])
        empty = Context(date(2024, 2, 1), date(2024, 2, 29))
        self.assertEqual(assert_parity(self, self.con, empty), [])


class RankingClientTests(unittest.TestCase):
    def setUp(self):
        self.context = Context(date(2024, 1, 1), date(2024, 1, 31),
                               channels=("ONLINE",), provinces=("BA",), products=(2,), top_n=1)
        self.config = MagicMock(project="demo-project")
        self.config.project = "demo-project"
        self.config.location = "US"
        self.config.maximum_bytes_billed = 1000000000

    def test_parameters_have_explicit_array_types_even_when_empty(self):
        ctx = Context(date(2024, 1, 1), date(2024, 1, 31))
        params = {p.name: p.to_api_repr() for p in query_parameters(ctx)}
        self.assertEqual(params["start_date"]["parameterType"], {"type": "DATE"})
        for name, kind in (("channels", "STRING"), ("provinces", "STRING"), ("products", "INT64")):
            self.assertEqual(params[name]["parameterType"],
                             {"type": "ARRAY", "arrayType": {"type": kind}})
            self.assertEqual(params[name]["parameterValue"], {"arrayValues": []})
        self.assertEqual(params["top_n"]["parameterType"], {"type": "INT64"})

    def test_unknown_filters_stop_before_ranking_query(self):
        self.config.query.return_value = [{"filter_name": "province", "value": "UNKNOWN"}]
        with self.assertRaisesRegex(ValueError, "desconocidos"):
            query_ranking(self.config, self.context)
        self.assertEqual(self.config.query.call_count, 1)

    def test_valid_request_uses_shared_client_and_bound_parameters(self):
        expected = [{"product_id": 2, "posicion": 1}]
        self.config.query.side_effect = [[], expected]
        self.assertEqual(query_ranking(self.config, self.context), expected)
        self.config.client.assert_called_once()
        self.assertEqual(self.config.query.call_count, 2)
        args = self.config.query.call_args.args
        self.assertIs(args[0], self.config.client.return_value)
        self.assertNotIn("'ONLINE'", args[1])
        self.assertEqual({p.name: p.value for p in args[2] if hasattr(p, "value")}["top_n"], 1)

    def test_project_identifier_is_validated_and_queries_are_read_only(self):
        with self.assertRaises(ValueError):
            ranking_queries("demo`; drop table x;--")
        for sql in ranking_queries("demo-project").values():
            tree = parse_one(sql, read="bigquery")
            self.assertFalse(any(tree.find_all(exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop)))

    def test_default_cli_prepares_without_creating_client_or_executing_queries(self):
        with patch("ranking_mensual.Config.from_env", return_value=self.config), \
                redirect_stdout(io.StringIO()) as output:
            main(["--channel", "ONLINE", "--top-n", "1"])
        report = json.loads(output.getvalue())
        self.assertEqual(report["mode"], "prepared")
        self.assertIn("ranking", report["queries"])
        self.config.client.assert_not_called()
        self.config.query.assert_not_called()

    def test_explicit_execute_reports_context_and_results(self):
        self.config.query.side_effect = [[], [{"product_id": 2, "ventas_producto_ars": Decimal("10.25")}]]
        with patch("ranking_mensual.Config.from_env", return_value=self.config), \
                redirect_stdout(io.StringIO()) as output:
            main(["--execute"])
        report = json.loads(output.getvalue())
        self.assertEqual(report["mode"], "executed")
        self.assertEqual(report["ranking"][0]["ventas_producto_ars"], "10.25")


if __name__ == "__main__":
    unittest.main()
