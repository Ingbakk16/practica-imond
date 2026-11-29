"""Exercise local DDL and dbt contracts offline, without changing raw/ or dw/."""

from contextlib import contextmanager
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
import sys
import unittest

import duckdb
from jinja2 import Environment, StrictUndefined
from sqlglot import transpile
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from run_sql import create_raw_views


def render(path):
    sql = Environment(undefined=StrictUndefined).from_string(path.read_text()).render(
        ref=lambda name: f'"{name}"'
    )
    return transpile(sql, read="bigquery", write="duckdb")[0]


def build_local(con):
    create_raw_views(con)
    for name in ("01_dimensiones.sql", "02_hechos.sql"):
        con.execute((ROOT / "sql" / name).read_text())


@contextmanager
def rollback(con):
    con.execute("begin")
    try:
        yield
    finally:
        con.execute("rollback")


class LocalConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        build_local(cls.con)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def assert_rejected(self, query, constraint):
        with rollback(self.con):
            # DuckDB can implement indexed UPDATEs as delete/insert. Remove only
            # downstream tables in this rolled-back fixture so their FK errors
            # cannot mask the CHECK/UNIQUE/NOT NULL rule being exercised.
            if query.lower().startswith("update "):
                target = query.split()[1]
                relations = self.con.execute("""
                    select distinct referenced_table, table_name from duckdb_constraints()
                    where schema_name = 'main' and constraint_type = 'FOREIGN KEY'
                """).fetchall()
                dropped = set()

                def drop_children(parent):
                    for referenced, child in relations:
                        if referenced == parent and child not in dropped:
                            drop_children(child)
                            self.con.execute(f'drop table "{child}"')
                            dropped.add(child)

                drop_children(target)
            with self.assertRaisesRegex(duckdb.ConstraintException, "(?i)" + constraint):
                self.con.execute(query)

    def test_historical_data_loads_with_unchanged_sales(self):
        self.assertEqual(self.con.execute("""
            select count(*), count(*) filter (where es_venta), sum(venta_neta)
            from fact_sales_order
        """).fetchone(), (11969, 10998, Decimal("382410636.00")))

    def test_all_historical_sql_controls_pass(self):
        self.con.execute((ROOT / "sql/03_consultas.sql").read_text())

    def test_nonpositive_and_null_quantity_are_rejected(self):
        for quantity, constraint in (("0", "CHECK"), ("-1", "CHECK"), ("NULL", "NOT NULL")):
            with self.subTest(quantity=quantity):
                self.assert_rejected(
                    f"update fact_sales_order_item set quantity = {quantity} "
                    "where order_item_id = (select min(order_item_id) from fact_sales_order_item)",
                    constraint,
                )

    def test_invalid_and_null_domains_are_rejected(self):
        for table, key, column in (
            ("dim_customer", "customer_key", "status"),
            ("dim_product", "product_key", "status"),
            ("fact_sales_order", "order_id", "status"),
            ("fact_payment", "payment_id", "status"),
            ("fact_payment", "payment_id", "method"),
            ("fact_shipment", "shipment_id", "status"),
        ):
            for value in ("'INVALID'", "''", "NULL"):
                with self.subTest(table=table, column=column, value=value):
                    self.assert_rejected(
                        f"update {table} set {column} = {value} "
                        f"where {key} = (select min({key}) from {table} where {key} > 0)",
                        "CHECK|NOT NULL",
                    )

    def test_real_customer_and_store_require_their_attributes(self):
        for table, key, columns in (
            ("dim_customer", "customer_key",
             ("customer_id", "email", "last_name", "status", "created_at")),
            ("dim_store", "store_key", ("store_id", "address_id", "city", "province_code")),
        ):
            for column in columns:
                with self.subTest(table=table, column=column):
                    self.assert_rejected(
                        f"update {table} set {column} = NULL where {key} = 1", "CHECK"
                    )

    def test_blank_and_duplicate_email_are_rejected(self):
        for email in ("''", "'   '", "(select email from dim_customer where customer_key = 2)"):
            with self.subTest(email=email):
                self.assert_rejected(
                    f"update dim_customer set email = {email} where customer_key = 1",
                    "CHECK|UNIQUE",
                )

    def test_all_declared_foreign_keys_reject_orphans(self):
        constraints = self.con.execute("""
            select table_name, constraint_column_names from duckdb_constraints()
            where schema_name = 'main' and constraint_type = 'FOREIGN KEY'
        """).fetchall()
        self.assertEqual(len(constraints), 32)
        for table, columns in constraints:
            column, = columns
            key, = self.con.execute("""
                select unnest(constraint_column_names) from duckdb_constraints()
                where table_name = ? and constraint_type = 'PRIMARY KEY'
            """, [table]).fetchone()
            with self.subTest(table=table, column=column):
                self.assert_rejected(
                    f"insert into {table} select * replace "
                    f"(-900000 as {key}, -900000 as {column}) from {table} limit 1",
                    "foreign key",
                )

    def test_all_not_null_constraints_reject_nulls(self):
        constraints = self.con.execute("""
            select table_name, unnest(constraint_column_names) from duckdb_constraints()
            where schema_name = 'main' and constraint_type = 'NOT NULL'
        """).fetchall()
        for table, column in constraints:
            key, = self.con.execute("""
                select unnest(constraint_column_names) from duckdb_constraints()
                where table_name = ? and constraint_type = 'PRIMARY KEY'
            """, [table]).fetchone()
            with self.subTest(table=table, column=column):
                self.assert_rejected(
                    f"update {table} set {column} = NULL "
                    f"where {key} = (select min({key}) from {table} where {key} > 0)",
                    "NOT NULL",
                )

    def test_all_primary_and_unique_keys_reject_duplicates(self):
        constraints = self.con.execute("""
            select table_name, unnest(constraint_column_names) from duckdb_constraints()
            where schema_name = 'main' and constraint_type in ('PRIMARY KEY', 'UNIQUE')
        """).fetchall()
        for table, column in constraints:
            key, = self.con.execute("""
                select unnest(constraint_column_names) from duckdb_constraints()
                where table_name = ? and constraint_type = 'PRIMARY KEY'
            """, [table]).fetchone()
            with self.subTest(table=table, column=column):
                self.assert_rejected(
                    f"update {table} set {column} = "
                    f"(select {column} from {table} where {key} = (select max({key}) from {table})) "
                    f"where {key} = (select min({key}) from {table} where {key} > 0)",
                    "PRIMARY KEY|UNIQUE",
                )

    def test_unknown_members_remain_optional_but_cannot_impersonate_real_members(self):
        self.assertEqual(self.con.execute("""
            select customer_id, email, last_name, status, created_at
            from dim_customer where customer_key = -1
        """).fetchone(), (None,) * 5)
        self.assertEqual(self.con.execute("""
            select store_id, address_id, city, province_code
            from dim_store where store_key = -1
        """).fetchone(), (None,) * 4)
        self.assert_rejected(
            "update dim_customer set email = 'unknown@example.com' where customer_key = -1", "CHECK"
        )
        self.assert_rejected("update dim_store set city = 'Desconocida' where store_key = -1", "CHECK")

    def test_inactive_members_and_refunds_are_preserved(self):
        for entity in ("customer", "product"):
            self.assertEqual(self.con.execute(
                f"select count(*) from dim_{entity} where status = 'I'"
            ).fetchone(), self.con.execute(
                f"select count(*) from raw.{entity} where status = 'I'"
            ).fetchone())
        for table in ("fact_sales_order", "fact_payment"):
            self.assertGreater(self.con.execute(
                f"select count(*) from {table} where status = 'REFUNDED'"
            ).fetchone()[0], 0)
        self.assertEqual(self.con.execute("""
            select count(*) from fact_sales_order where status = 'REFUNDED'
            and (es_venta or venta_neta <> 0)
        """).fetchone()[0], 0)
        with rollback(self.con):
            self.con.execute("update dim_product set status = 'I' where product_key = 1")
            self.assertEqual(self.con.execute(
                "select status from dim_product where product_key = 1"
            ).fetchone()[0], "I")

    def test_optional_events_and_anonymous_sessions_are_preserved(self):
        self.assertEqual(self.con.execute("""
            select count(*) filter (where customer_key = -1),
                   count(distinct customer_key) filter (where customer_key <> -1),
                   count(*) filter (where ended_at is null and duration_seconds is null)
            from fact_web_session
        """).fetchone(), (70751, 3077, 3024))
        for table, predicate, count in (
            ("fact_payment", "paid_at is null and paid_date_key is null and payment_delay_seconds is null", 566),
            ("fact_shipment", "delivered_at is null and delivered_date_key is null and delivery_seconds is null", 153),
        ):
            with self.subTest(table=table):
                self.assertEqual(self.con.execute(
                    f"select count(*) from {table} where {predicate}"
                ).fetchone()[0], count)

    def test_optional_attributes_accept_null(self):
        for table, assignment in (
            ("dim_product", "category = NULL, family = NULL"),
            ("fact_nps_response", "comment = NULL"),
            ("fact_web_session", "ended_at = NULL, duration_seconds = NULL"),
            ("fact_payment", "paid_at = NULL, paid_date_key = NULL, transaction_ref = NULL, payment_delay_seconds = NULL"),
            ("fact_shipment", "tracking_number = NULL, shipped_at = NULL, delivered_at = NULL, "
             "shipped_date_key = NULL, delivered_date_key = NULL, delivery_seconds = NULL"),
        ):
            with self.subTest(table=table), rollback(self.con):
                self.con.execute(f"update {table} set {assignment}")

    def test_existing_score_and_duration_checks_reject_invalid_values(self):
        for score in (-1, 11):
            self.assert_rejected(
                f"update fact_nps_response set score = {score} "
                "where nps_id = (select min(nps_id) from fact_nps_response)", "CHECK"
            )
        self.assert_rejected(
            "update fact_web_session set duration_seconds = -1 "
            "where session_id = (select min(session_id) from fact_web_session)", "CHECK"
        )


class DbtConstraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        create_raw_views(cls.con)
        for path in (ROOT / "raw").glob("*.csv"):
            cls.con.execute(f"create view stg_{path.stem} as select * from raw.{path.stem}")
        for name in (
            "dim_date", "dim_channel", "dim_province", "dim_product", "dim_customer", "dim_store",
            "fact_sales_order", "fact_sales_order_item", "fact_web_session", "fact_nps_response",
            "fact_payment", "fact_shipment",
        ):
            cls.con.execute(f'create table "{name}" as {render(ROOT / "dbt/models/marts" / (name + ".sql"))}')
        cls.contracts = {
            name: render(ROOT / "dbt/tests" / name)
            for name in ("warehouse_constraints.sql", "session_customer_preservation.sql", "order_financial_rules.sql")
        }
        # Render dbt's real default generic-test macros, not a second implementation.
        macro_dir = files("dbt.include.global_project").joinpath("macros/generic_test_sql")
        source = "\n".join(
            macro_dir.joinpath(name + ".sql").read_text()
            for name in ("not_null", "unique", "accepted_values", "relationships")
        )
        macros = Environment(undefined=StrictUndefined).from_string(source).make_module(
            {"should_store_failures": lambda: False}
        )
        cls.generic_tests = {}
        schema = yaml.safe_load((ROOT / "dbt/models/marts/schema.yml").read_text())
        for model in schema["models"]:
            for column in model["columns"]:
                for test in column.get("data_tests", []):
                    name, config = (test, {}) if isinstance(test, str) else next(iter(test.items()))
                    arguments = dict(config.get("arguments", {}))
                    if "to" in arguments:
                        arguments["to"] = Environment().from_string(
                            "{{ " + arguments["to"] + " }}"
                        ).render(ref=lambda name: f'"{name}"')
                    macro = getattr(macros, "default__test_" + name)
                    cls.generic_tests[model["name"], column["name"], name] = str(
                        macro(model=f'"{model["name"]}"', column_name=column["name"], **arguments)
                    )

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_historical_dbt_models_pass_all_contracts(self):
        for name, sql in {**self.generic_tests, **self.contracts}.items():
            with self.subTest(contract=name):
                self.assertEqual(self.con.execute(sql).fetchall(), [])

    def test_generic_tests_cover_every_local_pk_fk_not_null_and_unique(self):
        with duckdb.connect(":memory:") as local:
            build_local(local)
            constraints = local.execute("""
                select table_name, constraint_type, constraint_column_names,
                       referenced_table, referenced_column_names
                from duckdb_constraints() where schema_name = 'main'
            """).fetchall()
        for table, kind, columns, parent, targets in constraints:
            for column in columns:
                required = {
                    "PRIMARY KEY": ("unique", "not_null"), "UNIQUE": ("unique",),
                    "NOT NULL": ("not_null",), "FOREIGN KEY": ("relationships",),
                }.get(kind, ())
                for name in required:
                    with self.subTest(table=table, column=column, test=name):
                        self.assertIn((table, column, name), self.generic_tests)
                        if name == "relationships":
                            sql = self.generic_tests[table, column, name]
                            self.assertIn(f'from "{parent}"', sql)
                            self.assertIn(f"select {targets[0]} as to_field", sql)

    def test_generic_tests_detect_invalid_domains_nulls_duplicates_and_orphans(self):
        cases = (
            ("dim_customer", "status", "'INVALID'", "accepted_values"),
            ("dim_product", "status", "'INVALID'", "accepted_values"),
            ("fact_sales_order", "status", "'INVALID'", "accepted_values"),
            ("fact_payment", "status", "'INVALID'", "accepted_values"),
            ("fact_payment", "method", "'INVALID'", "accepted_values"),
            ("fact_shipment", "status", "'INVALID'", "accepted_values"),
            ("dim_customer", "email", "'duplicate@example.com'", "unique"),
            ("dim_product", "sku", "'duplicate'", "unique"),
            ("dim_channel", "code", "'duplicate'", "unique"),
            ("dim_province", "code", "'duplicate'", "unique"),
            ("fact_sales_order_item", "quantity", "NULL", "not_null"),
            ("dim_product", "list_price", "NULL", "not_null"),
            ("fact_sales_order_item", "order_id", "-900000", "relationships"),
        )
        for table, column, value, name in cases:
            with self.subTest(table=table, column=column, test=name), rollback(self.con):
                self.con.execute(f"update {table} set {column} = {value}")
                self.assertTrue(self.con.execute(self.generic_tests[table, column, name]).fetchall())

    def test_conditional_nullability_quantity_and_duration_fail_contract(self):
        cases = (
            ("dim_customer", "email = NULL", "customer_key > 0", "customer_attributes"),
            ("dim_customer", "email = '   '", "customer_key > 0", "customer_attributes"),
            ("dim_customer", "created_at = NULL", "customer_key > 0", "customer_attributes"),
            ("dim_customer", "email = 'unknown@example.com'", "customer_key = -1", "customer_attributes"),
            ("dim_store", "city = NULL", "store_key > 0", "store_attributes"),
            ("dim_store", "store_id = 999", "store_key = -1", "store_attributes"),
            ("fact_sales_order_item", "quantity = 0", "true", "positive_quantity"),
            ("fact_sales_order_item", "quantity = -1", "true", "positive_quantity"),
            ("fact_web_session", "duration_seconds = -1", "true", "session_duration"),
        )
        for table, change, predicate, issue in cases:
            with self.subTest(change=change, issue=issue), rollback(self.con):
                self.con.execute(f"update {table} set {change} where {predicate}")
                failures = self.con.execute(self.contracts["warehouse_constraints.sql"]).fetchall()
                self.assertTrue(failures)
                self.assertEqual({row[0] for row in failures}, {issue})

    def test_anonymous_and_identified_sessions_cannot_be_interchanged(self):
        for predicate, key in (("customer_key = -1", 1), ("customer_key <> -1", -1)):
            with self.subTest(predicate=predicate), rollback(self.con):
                self.con.execute(f"update fact_web_session set customer_key = {key} where {predicate}")
                self.assertTrue(self.con.execute(self.contracts["session_customer_preservation.sql"]).fetchall())

    def test_refunds_cannot_count_as_sales(self):
        with rollback(self.con):
            self.con.execute("""
                update fact_sales_order set es_venta = true, venta_neta = total_amount
                where status = 'REFUNDED'
            """)
            self.assertTrue(self.con.execute(self.contracts["order_financial_rules.sql"]).fetchall())

    def test_inactive_members_are_valid_and_preserved_in_dbt(self):
        for entity in ("customer", "product"):
            with self.subTest(entity=entity), rollback(self.con):
                self.assertEqual(self.con.execute(
                    f"select count(*) from dim_{entity} where status = 'I'"
                ).fetchone(), self.con.execute(
                    f"select count(*) from raw.{entity} where status = 'I'"
                ).fetchone())
                self.con.execute(f"update dim_{entity} set status = 'I' where {entity}_key > 0")
                self.assertEqual(self.con.execute(
                    self.generic_tests[f"dim_{entity}", "status", "accepted_values"]
                ).fetchall(), [])
                self.assertEqual(self.con.execute(
                    self.contracts["warehouse_constraints.sql"]
                ).fetchall(), [])


if __name__ == "__main__":
    unittest.main()
