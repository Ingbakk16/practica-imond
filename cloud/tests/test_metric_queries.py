"""Paridad offline de los KPIs BigQuery con el contrato local."""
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
from calculate_metrics import Context, FAMILIES, TABLES, calculate, load_exports
from metricas import main, metric_queries, parameters_for_sql, query_metrics


def execute_bigquery(con, sql, context):
    for name in TABLES:
        sql = sql.replace(f"`demo-project.ecobottle_analytics.{name}`", f"`{name}`")
    sql = transpile(sql, read="bigquery", write="duckdb", unsupported_level="RAISE")[0]
    names = set(re.findall(r"\$([a-z_]+)", sql))
    cursor = con.execute(sql, {k: v for k, v in context.parameters().items() if k in names})
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def compare_metrics(test, con, context):
    expected = calculate(con, context, coverage=False)
    queries = metric_queries("demo-project")
    result = {}
    for family in FAMILIES:
        with test.subTest(family=family, context=context):
            actual = execute_bigquery(con, queries[family], context)
            result[family] = actual
            test.assertEqual(len(actual), len(expected[family]))
            for remote, local in zip(actual, expected[family]):
                test.assertEqual(remote.keys(), local.keys())
                for key, value in local.items():
                    if isinstance(value, float):
                        test.assertAlmostEqual(remote[key], value, delta=1e-8)
                    else:
                        test.assertEqual(remote[key], value, f"{family}.{key}")
    return result


def total(results, family):
    return next(row for row in results[family] if row["level"] == "total")


class HistoricalMetricParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_historical_references_and_all_result_levels(self):
        result = compare_metrics(self, self.con, Context(date(2024, 1, 1), date(2025, 9, 30)))
        self.assertEqual(total(result, "sales")["ventas_ars"], Decimal("382410636"))
        self.assertEqual(total(result, "sales")["pedidos"], 10998)
        self.assertEqual(total(result, "sessions")["usuarios_identificados_activos"], 3077)
        self.assertEqual(total(result, "sessions")["usuarios_activos"], 73828)
        self.assertEqual(total(result, "nps")["respuestas"], 3083)

    def test_january_partial_dates_and_filter_combinations(self):
        contexts = [
            Context(date(2024, 1, 1), date(2024, 1, 31)),
            Context(date(2024, 1, 15), date(2024, 2, 10), channels=("ONLINE",),
                    provinces=("BA", "CBA"), products=(2,), top_n=1),
            Context(date(2024, 1, 1), date(2025, 1, 31), channels=("OFFLINE", "ONLINE"),
                    provinces=("BA", "SF"), products=(1, 2)),
            Context(date(2024, 2, 29), date(2024, 2, 29), channels=("OFFLINE",)),
        ]
        for context in contexts:
            compare_metrics(self, self.con, context)

    def test_empty_period_keeps_total_counts_zero_and_ratios_null(self):
        result = compare_metrics(self, self.con, Context(date(2023, 1, 1), date(2023, 12, 31)))
        self.assertEqual(total(result, "sales")["pedidos"], 0)
        self.assertEqual(total(result, "products")["unidades_vendidas"], 0)
        self.assertEqual(total(result, "sessions")["sesiones_anonimas"], 0)
        self.assertEqual(total(result, "nps")["promotores"], 0)
        self.assertIsNone(total(result, "sales")["ticket_promedio_ars"])
        self.assertIsNone(total(result, "nps")["nps"])
        self.assertIsNone(total(result, "sessions")["duracion_media_segundos"])


class SyntheticMetricParityTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.execute("""
            create table dim_channel as
                select * from (values (1, 'ONLINE'), (2, 'OFFLINE')) t(channel_key, code);
            create table dim_province as
                select * from (values (1, 'BA'), (2, 'CBA')) t(province_key, code);
            create table dim_product as
                select * from (values (1, 10, 'A'), (2, 20, 'B')) t(product_key, product_id, name);
            create table fact_sales_order(
                order_id integer, order_date timestamp, channel_key integer,
                province_key integer, customer_key integer, es_venta boolean,
                venta_neta decimal(18,2));
            insert into fact_sales_order values
                (1, '2024-01-31 23:59:59', 1, 1, 7, true, 121),
                (2, '2024-02-01', 2, 2, 7, true, 242),
                (3, '2024-02-29 23:59:59', 1, 2, 8, true, 363),
                (4, '2024-01-01', 1, 1, 9, false, 0);
            create table fact_sales_order_item(
                order_id integer, product_key integer, es_venta boolean,
                quantity integer, venta_neta decimal(18,2));
            insert into fact_sales_order_item values
                (1, 1, true, 1, 50), (1, 2, true, 1, 50),
                (2, 1, true, 2, 200), (3, 2, true, 3, 300),
                (4, 1, false, 1, 0);
            create table fact_web_session(
                started_at timestamp, customer_key integer, duration_seconds bigint);
            insert into fact_web_session values
                ('2024-01-01', 7, 10), ('2024-02-01', 7, 30),
                ('2024-02-02', -1, null), ('2024-02-03', -1, 0);
            create table fact_nps_response(
                responded_at timestamp, channel_key integer, score integer);
            insert into fact_nps_response values
                ('2024-01-01', 1, 10), ('2024-02-01', 1, 0),
                ('2024-02-02', 2, 7), ('2024-02-29 23:59:59', 2, 9);
        """)

    def test_distincts_ratios_and_order_grain(self):
        result = compare_metrics(self, self.con, Context(date(2024, 1, 1), date(2024, 2, 29)))
        self.assertEqual(total(result, "sales")["clientes_compradores"], 2)
        self.assertEqual(total(result, "sales")["ticket_promedio_ars"], 242)
        self.assertEqual(total(result, "sessions")["usuarios_identificados_activos"], 1)
        self.assertAlmostEqual(total(result, "sessions")["duracion_media_segundos"], 40 / 3)
        self.assertEqual(total(result, "nps")["nps"], 25)
        self.assertEqual(total(result, "products")["ventas_producto_ars"], Decimal("600"))

    def test_filters_only_apply_to_their_business_population(self):
        base = compare_metrics(self, self.con, Context(date(2024, 1, 1), date(2024, 2, 29)))
        filtered = compare_metrics(self, self.con, Context(
            date(2024, 1, 1), date(2024, 2, 29), channels=("ONLINE",),
            provinces=("BA",), products=(20,),
        ))
        self.assertEqual(base["sessions"], filtered["sessions"])
        self.assertEqual(total(filtered, "nps")["respuestas"], 2)
        self.assertEqual(total(filtered, "sales")["ventas_ars"], Decimal("121"))
        self.assertEqual(total(filtered, "products")["ventas_producto_ars"], Decimal("50"))

    def test_only_anonymous_sessions_and_no_closures(self):
        result = compare_metrics(self, self.con, Context(date(2024, 2, 2), date(2024, 2, 2)))
        sessions = total(result, "sessions")
        self.assertEqual(sessions["sesiones_anonimas"], 1)
        self.assertEqual(sessions["usuarios_identificados_activos"], 0)
        self.assertIsNone(sessions["duracion_media_segundos"])
        self.assertEqual(total(result, "nps")["nps"], 0)

    def test_dates_are_inclusive_and_each_fact_uses_its_own_date(self):
        result = compare_metrics(self, self.con, Context(date(2024, 2, 29), date(2024, 2, 29)))
        self.assertEqual(total(result, "sales")["pedidos"], 1)
        self.assertEqual(total(result, "nps")["nps"], 100)
        self.assertEqual(total(result, "sessions")["sesiones"], 0)


class MetricClientTests(unittest.TestCase):
    def setUp(self):
        self.context = Context(date(2024, 1, 1), date(2024, 1, 31),
                               channels=("ONLINE",), provinces=("BA",), products=(2,))
        self.config = MagicMock()
        self.config.project = "demo-project"
        self.config.location = "US"
        self.config.maximum_bytes_billed = 1000000000

    def test_queries_are_read_only_and_project_is_validated(self):
        with self.assertRaises(ValueError):
            metric_queries("bad`; drop table x;--")
        queries = metric_queries("demo-project")
        self.assertEqual(set(queries), {"validate_filters", *FAMILIES})
        for sql in queries.values():
            tree = parse_one(sql, read="bigquery")
            self.assertFalse(any(tree.find_all(exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop)))

    def test_each_query_receives_only_its_named_typed_parameters(self):
        expected = {
            "validate_filters": {"channels", "provinces", "products"},
            "sales": {"start_date", "end_date", "channels", "provinces"},
            "sessions": {"start_date", "end_date"},
            "nps": {"start_date", "end_date", "channels"},
            "products": {"start_date", "end_date", "channels", "provinces", "products"},
            "ranking": {"start_date", "end_date", "channels", "provinces", "products", "top_n"},
        }
        for name, sql in metric_queries("demo-project").items():
            params = parameters_for_sql(self.context, sql)
            self.assertEqual({p.name for p in params}, expected[name])
            self.assertTrue(all("parameterType" in p.to_api_repr() for p in params))

    def test_validation_failure_stops_before_any_metric_query(self):
        self.config.query.return_value = [{"filter_name": "product", "value": "999"}]
        with self.assertRaisesRegex(ValueError, "desconocidos"):
            query_metrics(self.config, self.context)
        self.assertEqual(self.config.query.call_count, 1)

    def test_valid_request_reuses_client_and_returns_all_families(self):
        self.config.query.side_effect = [[], *[[{"family": family}] for family in FAMILIES]]
        result = query_metrics(self.config, self.context)
        self.assertEqual(result, {family: [{"family": family}] for family in FAMILIES})
        self.config.client.assert_called_once()
        self.assertEqual(self.config.query.call_count, 6)
        for call in self.config.query.call_args_list:
            self.assertIs(call.args[0], self.config.client.return_value)
            self.assertNotIn("'ONLINE'", call.args[1])

    def test_failed_metric_stops_without_returning_partial_results(self):
        self.config.query.side_effect = [[], [{"ventas_ars": Decimal("10")}],
                                         RuntimeError("query failed")]
        with self.assertRaisesRegex(RuntimeError, "query failed"):
            query_metrics(self.config, self.context)
        self.assertEqual(self.config.query.call_count, 3)

    def test_prepare_cli_does_not_connect(self):
        with patch("metricas.Config.from_env", return_value=self.config), \
                redirect_stdout(io.StringIO()) as output:
            main(["--channel", "ONLINE", "--product", "2"])
        report = json.loads(output.getvalue())
        self.assertEqual(report["mode"], "prepared")
        self.assertEqual(set(report["queries"]), {"validate_filters", *FAMILIES})
        self.config.client.assert_not_called()
        self.config.query.assert_not_called()

    def test_execute_cli_serializes_exact_decimals_and_nulls(self):
        self.config.query.side_effect = [
            [], [{"ventas_ars": Decimal("10.25"), "ticket_promedio_ars": None}], [], [], [], [],
        ]
        with patch("metricas.Config.from_env", return_value=self.config), \
                redirect_stdout(io.StringIO()) as output:
            main(["--execute"])
        report = json.loads(output.getvalue())
        self.assertEqual(report["mode"], "executed")
        self.assertEqual(report["metrics"]["sales"][0]["ventas_ars"], "10.25")
        self.assertIsNone(report["metrics"]["sales"][0]["ticket_promedio_ars"])


if __name__ == "__main__":
    unittest.main()
