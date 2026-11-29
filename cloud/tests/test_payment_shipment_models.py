import contextlib
import io
from pathlib import Path
import sys
import unittest

import duckdb
from jinja2 import Environment
from sqlglot import transpile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from run_sql import create_raw_views
from validate_warehouse import Audit


def render(path, cloud_facts=False):
    def ref(name):
        if cloud_facts and name in ("fact_payment", "fact_shipment"):
            return f'"cloud_{name}"'
        return f'"{name}"'

    sql = Environment().from_string(path.read_text()).render(
        ref=ref, source=lambda schema, name: f'"{schema}"."{name}"'
    )
    return transpile(sql, read="bigquery", write="duckdb")[0]


class PaymentShipmentModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        create_raw_views(cls.con)
        for name in ("01_dimensiones.sql", "02_hechos.sql"):
            cls.con.execute((ROOT / "sql" / name).read_text())
        for entity in ("payment", "shipment", "sales_order", "web_session", "nps_response"):
            cls.con.execute(f"create view stg_{entity} as select * from raw.{entity}")
        for entity in ("payment", "shipment"):
            path = ROOT / f"dbt/models/marts/fact_{entity}.sql"
            cls.con.execute(f"create table cloud_fact_{entity} as {render(path)}")
        cls.contract = render(ROOT / "dbt/tests/payment_shipment_preservation.sql", cloud_facts=True)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def test_local_cloud_parity_and_source_contract(self):
        self.assertEqual(self.con.execute(self.contract).fetchall(), [])
        for entity in ("payment", "shipment"):
            with self.subTest(entity=entity):
                self.assertEqual(self.con.execute(f"""
                    (select * from fact_{entity} except all select * from cloud_fact_{entity})
                    union all
                    (select * from cloud_fact_{entity} except all select * from fact_{entity})
                """).fetchall(), [])
        audit = Audit(self.con)
        with contextlib.redirect_stdout(io.StringIO()):
            audit.payment_shipment_coverage()
        self.assertEqual(audit.failures, 0)

    def test_optional_dates_and_all_states_are_preserved(self):
        self.assertEqual(self.con.execute("""
            select status, count(*) from fact_payment group by status order by status
        """).fetchall(), [("FAILED", 565), ("PAID", 10998), ("PENDING", 1), ("REFUNDED", 405)])
        self.assertEqual(self.con.execute("""
            select status, count(*) from fact_shipment group by status order by status
        """).fetchall(), [("CANCELLED", 93), ("DELIVERED", 6856), ("READY", 9), ("SHIPPED", 51)])
        self.assertEqual(self.con.execute("""
            select count(*) from fact_payment
            where paid_at is null and paid_date_key is null and payment_delay_seconds is null
        """).fetchone()[0], 566)
        self.assertEqual(self.con.execute("""
            select count(*) from fact_shipment
            where delivered_at is null and delivered_date_key is null and delivery_seconds is null
        """).fetchone()[0], 153)

    def test_contract_detects_changes_even_when_row_counts_match(self):
        changes = (
            ("payment", "method = 'CASH'"),
            ("payment", "amount = amount + 1"),
            ("payment", "paid_date_key = null"),
            ("payment", "channel_key = 2"),
            ("payment", "payment_delay_seconds = 0"),
            ("shipment", "tracking_number = 'incorrecto'"),
            ("shipment", "delivered_date_key = null"),
            ("shipment", "delivery_seconds = 0"),
        )
        for entity, change in changes:
            with self.subTest(entity=entity, change=change):
                self.con.execute("begin")
                try:
                    key = f"{entity}_id"
                    self.con.execute(f"""
                        update cloud_fact_{entity} set {change}
                        where {key} = (select min({key}) from cloud_fact_{entity})
                    """)
                    failures = self.con.execute(self.contract).fetchall()
                    self.assertEqual(len(failures), 1)
                    self.assertEqual(failures[0][0], entity)
                finally:
                    self.con.execute("rollback")

    def test_missing_and_extra_rows_fail_contract(self):
        for entity in ("payment", "shipment"):
            for mutation in (
                f"delete from cloud_fact_{entity} where {entity}_id = (select min({entity}_id) from cloud_fact_{entity})",
                f"update cloud_fact_{entity} set {entity}_id = -2 where {entity}_id = (select min({entity}_id) from cloud_fact_{entity})",
            ):
                with self.subTest(entity=entity, mutation=mutation):
                    self.con.execute("begin")
                    try:
                        self.con.execute(mutation)
                        self.assertTrue(self.con.execute(self.contract).fetchall())
                    finally:
                        self.con.execute("rollback")

    def test_multiple_operations_do_not_change_sales(self):
        before = self.con.execute("select count(*), sum(venta_neta) from fact_sales_order").fetchone()
        self.con.execute("begin")
        try:
            for entity in ("payment", "shipment"):
                self.con.execute(f"""
                    insert into fact_{entity}
                    select * replace (-2 as {entity}_id) from fact_{entity} limit 1
                """)
            after = self.con.execute("select count(*), sum(venta_neta) from fact_sales_order").fetchone()
            self.assertEqual(before, after)
            audit = Audit(self.con)
            with contextlib.redirect_stdout(io.StringIO()):
                audit.payment_shipment_coverage()
            self.assertGreater(audit.failures, 0)
        finally:
            self.con.execute("rollback")

    def test_calendar_covers_payment_and_shipment_event_dates(self):
        self.con.execute("begin")
        try:
            self.con.execute("""create or replace view stg_payment as
                select timestamp '2025-10-03 12:00:00' as paid_at""")
            self.con.execute("""create or replace view stg_shipment as
                select timestamp '2025-10-04 12:00:00' as shipped_at,
                       timestamp '2025-10-08 12:00:00' as delivered_at""")
            calendar = render(ROOT / "dbt/models/marts/dim_date.sql")
            self.assertEqual(self.con.execute(f"select max(date_key) from ({calendar})").fetchone()[0], 20251008)
        finally:
            self.con.execute("rollback")

    def test_daily_staging_excludes_incomplete_batches(self):
        self.con.execute("begin")
        try:
            self.con.execute("create schema ops")
            self.con.execute("""create table ops.daily_batches as
                select 'complete' as batch_id, 'complete' as status
                union all select 'partial', 'loading'""")
            for entity in ("payment", "shipment"):
                self.con.execute(f"""create table raw.daily_{entity} as
                    select r.*, b.batch_id from raw.{entity} as r
                    cross join ops.daily_batches as b
                    where r.{entity}_id = (select min({entity}_id) from raw.{entity})""")
                sql = render(ROOT / f"dbt/models/staging/stg_{entity}.sql")
                count = self.con.execute(f"select count(*) from ({sql})").fetchone()[0]
                historical = self.con.execute(f"select count(*) from raw.{entity}").fetchone()[0]
                self.assertEqual(count, historical + 1)
        finally:
            self.con.execute("rollback")


if __name__ == "__main__":
    unittest.main()
