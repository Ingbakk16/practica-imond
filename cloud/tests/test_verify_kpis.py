"""Execute the kpi_* acceptance checks locally, including deliberate corruption."""

from datetime import date
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import Mock

import duckdb
from sqlglot import transpile
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT))
from calculate_metrics import load_exports
from export_catalog import SEED_PATH
from test_kpi_models import build
from verify_kpis import HISTORICAL, ROW_COUNTS, acceptance_sql, verify


class VerifyKpiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")
        build(cls.con, SEED_PATH)
        cls.con.execute("""CREATE TABLE daily_batches AS
            SELECT '2026-11-03' batch_id, 'fingerprint' fingerprint, 'complete' status""")
        cls.con.execute("""CREATE TABLE daily_validations AS
            SELECT '2026-11-03' batch_id, 'fingerprint' fingerprint, CURRENT_TIMESTAMP validated_at""")

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def setUp(self):
        self.con.execute("BEGIN TRANSACTION")

    def tearDown(self):
        self.con.execute("ROLLBACK")

    def failures(self, expected=None):
        sql = acceptance_sql("demo-project", expected is not None)
        sql = re.sub(r'`demo-project\.ecobottle_(?:analytics|ops)\.([a-z_]+)`', r'"\1"', sql)
        if expected:
            sql = sql.replace("@expected_date", f"DATE '{expected}'")
        return {row[0] for row in self.con.execute(transpile(sql, read="bigquery", write="duckdb")[0]).fetchall()}

    def test_current_kpis_and_watermark_pass(self):
        self.assertEqual(self.failures("2026-11-03"), set())
        self.assertEqual(self.failures("2026-11-04"), {"expected_business_date"})

    def test_every_table_count_is_checked(self):
        for table in ROW_COUNTS:
            self.assertIn(f"rows_{table}", acceptance_sql("demo-project"))

    def test_tampered_amount_and_nps_fail(self):
        self.con.execute(f"UPDATE kpi_sales SET ventas_ars = ventas_ars + 1 WHERE context_id = '{HISTORICAL}' AND level = 'total'")
        self.con.execute(f"UPDATE kpi_nps SET nps = nps + 1 WHERE context_id = '{HISTORICAL}' AND level = 'total'")
        self.assertEqual(self.failures(), {"historical_sales", "historical_nps"})

    def test_duplicated_or_missing_rows_fail(self):
        self.con.execute(f"INSERT INTO kpi_sessions SELECT * FROM kpi_sessions WHERE context_id = '{HISTORICAL}' AND level = 'total'")
        self.con.execute("DELETE FROM kpi_ranking WHERE posicion = 1")
        self.assertEqual(self.failures(), {"rows_kpi_sessions", "historical_sessions", "rows_kpi_ranking"})

    def test_null_ticket_is_not_accepted_as_reference(self):
        self.con.execute(f"UPDATE kpi_sales SET ticket_promedio_ars = NULL WHERE context_id = '{HISTORICAL}' AND level = 'total'")
        self.assertEqual(self.failures(), {"historical_sales"})

    def test_unvalidated_batch_fails(self):
        self.con.execute("UPDATE daily_validations SET fingerprint = 'wrong'")
        self.assertIn("unvalidated_batches", self.failures())

    def test_failed_acceptance_writes_evidence_and_raises(self):
        config = Mock(project="demo-project")
        config.query.return_value = [{"control": "expected_business_date"}]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "acceptance.json"
            with self.assertRaisesRegex(ValueError, "expected_business_date"):
                verify(config, date(2026, 11, 3), output)
            self.assertFalse(json.loads(output.read_text())["passed"])
        self.assertEqual(config.query.call_args.args[2][0].value, date(2026, 11, 3))

    def test_workflow_verifies_after_reconciliation_and_source_preservation(self):
        steps = yaml.safe_load((ROOT / ".github/workflows/bigquery.yml").read_text())["jobs"]["historical"]["steps"]
        names = [step["name"] for step in steps]
        index = names.index("Verify Power BI KPI tables")
        self.assertGreater(index, names.index("Rebuild and reconcile after daily load"))
        self.assertGreater(index, names.index("Verify source preservation"))
        self.assertIn("success()", steps[index]["if"])
        self.assertIn("verify_kpis.py", steps[index]["run"])
        self.assertIn("--expected-date", steps[index]["run"])
        self.assertFalse(any("looker" in name.lower() for name in names))


if __name__ == "__main__":
    unittest.main()
