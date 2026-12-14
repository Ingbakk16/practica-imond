from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
import sys
import unittest

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_sql import create_raw_views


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


if __name__ == "__main__":
    unittest.main()
