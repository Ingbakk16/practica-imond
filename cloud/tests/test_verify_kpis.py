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
from test_kpi_models import build, create_ops
from verify_kpis import HISTORICAL, ROW_COUNTS, acceptance_sql, verify


class VerifyKpiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")
        # Un lote validado sin pedidos: avanza datos_hasta y los períodos abiertos sin cambiar cifras.
        create_ops(cls.con)
        cls.con.execute("INSERT INTO daily_batches VALUES ('2026-11-03', 'fingerprint', '{}', 'complete')")
        cls.con.execute("INSERT INTO daily_validations VALUES ('2026-11-03', 'fingerprint', CURRENT_TIMESTAMP)")
        build(cls.con, SEED_PATH)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def setUp(self):
        self.con.execute("BEGIN TRANSACTION")

    def tearDown(self):
        self.con.execute("ROLLBACK")

    def failures(self, expected=None, dataset="ecobottle_analytics"):
        sql = acceptance_sql("demo-project", expected is not None, dataset)
        sql = re.sub(r'`demo-project\.ecobottle_(?:analytics|bi|ops)\.([a-z_]+)`', r'"\1"', sql)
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
        # El corte original es la base del Histórico: alterarlo rompe también el incremento.
        self.assertEqual(self.failures(), {"historical_sales", "historical_nps",
                                           "historico_equals_original_plus_batches"})

    def label_context(self, periodo):
        return self.con.execute("""SELECT context_id FROM kpi_contexts WHERE periodo = ?
            AND canal = 'Todos' AND provincia = 'Todas'""", [periodo]).fetchone()[0]

    def test_growing_periods_must_equal_validated_batches(self):
        for periodo, control in (("Histórico", "historico_equals_original_plus_batches"),
                                 ("2025", "year_2025_equals_jan_sep_plus_batches"),
                                 ("2026", "year_2026_equals_its_batches")):
            with self.subTest(periodo=periodo):
                context_id = self.label_context(periodo)
                self.con.execute(f"UPDATE kpi_sales SET pedidos = pedidos + 1 WHERE context_id = '{context_id}' AND level = 'total'")
                self.assertEqual(self.failures(), {control})
                self.con.execute(f"UPDATE kpi_sales SET pedidos = pedidos - 1 WHERE context_id = '{context_id}' AND level = 'total'")

    def test_nps_cannot_grow_with_daily_batches(self):
        context_id = self.label_context("Histórico")
        self.con.execute(f"UPDATE kpi_nps SET respuestas = respuestas + 5 WHERE context_id = '{context_id}' AND level = 'total'")
        self.assertEqual(self.failures(), {"daily_batches_add_no_nps"})

    def test_publication_and_contexts_share_one_cutoff(self):
        self.con.execute("UPDATE kpi_contexts SET datos_hasta = DATE '2026-11-02' WHERE orden = 1")
        self.assertEqual(self.failures(), {"publication_consistency"})

    def test_published_dataset_is_checked_with_the_same_controls(self):
        sql = acceptance_sql("demo-project", dataset="ecobottle_bi")
        self.assertIn("ecobottle_bi.kpi_publication", sql)
        self.assertNotIn("ecobottle_analytics", sql)
        self.assertEqual(self.failures(dataset="ecobottle_bi"), set())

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
        order = ["Rebuild and reconcile after daily load", "Verify source preservation",
                 "Rebuild KPI layer with validated batches", "Verify Power BI KPI tables",
                 "Publish KPI tables for Power BI", "Verify published KPI tables"]
        positions = [names.index(name) for name in order]
        self.assertEqual(positions, sorted(positions), "validar → reconstruir KPI → verificar → publicar")
        for name in order[2:]:
            self.assertIn("success()", steps[names.index(name)]["if"])
        self.assertIn("kpi_covered_days+", steps[positions[2]]["run"])
        candidate, published = steps[positions[3]]["run"], steps[positions[5]]["run"]
        self.assertIn("verify_kpis.py", candidate)
        self.assertIn("--expected-date", candidate)
        self.assertIn("--dataset ecobottle_bi", published)
        self.assertIn("--expected-date", published)
        self.assertIn("publish_kpis.py", steps[positions[4]]["run"])
        self.assertFalse(any("looker" in name.lower() for name in names))


if __name__ == "__main__":
    unittest.main()
