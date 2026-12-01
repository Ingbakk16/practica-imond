"""Check presentation grains against local SQL, not the Desktop engine."""

from collections import defaultdict
import unittest

import duckdb

from calculate_metrics import ROOT, calculate, load_exports
from export_catalog import context_row, load_catalog
from powerbi.build_project import TABLES
from powerbi import build_project as b
from powerbi.build_storytelling import notes_for
from calculate_metrics import snapshot


class PowerBIDataContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(ROOT / "metrics/contextos.json")
        cls.results = {}
        with duckdb.connect(":memory:") as con:
            load_exports(con, ROOT / "dw")
            for entry in cls.catalog:
                cls.results[entry.context.context_id] = calculate(con, entry.context)

    def test_every_supported_selection_identifies_one_context(self):
        selections = defaultdict(list)
        for entry in self.catalog:
            row = context_row(entry)
            selections[row["periodo"], row["canal"], row["provincia"]].append(row["context_id"])
            # end_declarado/datos_hasta y el fin efectivo los resuelve dbt contra los lotes validados.
            computed = {"end_declarado", "datos_hasta"}
            self.assertTrue({c[0] for c in TABLES["kpi_contexts"]} - computed <= set(row))
        self.assertEqual(len(selections), len(self.catalog))
        self.assertTrue(all(len(ids) == 1 for ids in selections.values()))

    def test_model_columns_match_results_without_inventing_metrics(self):
        for context_id, families in self.results.items():
            for family, rows in families.items():
                expected = {c[0] for c in TABLES["kpi_" + family]}
                for row in rows:
                    with self.subTest(context=context_id, family=family):
                        self.assertEqual(expected, {"context_id"} | row.keys())

    def test_one_source_row_per_total_and_per_month(self):
        for context_id, families in self.results.items():
            for family in ("sales", "sessions", "nps", "products"):
                rows = families[family]
                with self.subTest(context=context_id, family=family):
                    self.assertEqual(sum(row["level"] == "total" for row in rows), 1)
                    monthly = [row["month_start"] for row in rows if row["level"] == "month"]
                    self.assertEqual(len(monthly), len(set(monthly)))
                    self.assertTrue(all(month is not None for month in monthly))

    def test_inapplicable_filters_preserve_the_whole_family(self):
        sessions_by_period, nps_by_period_channel = {}, {}
        for entry in self.catalog:
            context = entry.context
            families = self.results[context.context_id]
            period = context.start_date, context.end_date
            sessions = sessions_by_period.setdefault(period, families["sessions"])
            self.assertEqual(families["sessions"], sessions)
            nps = nps_by_period_channel.setdefault((period, context.channels), families["nps"])
            self.assertEqual(families["nps"], nps)

    def test_province_product_and_ranking_grains_do_not_need_aggregation(self):
        for context_id, families in self.results.items():
            for family, level, dimensions in (
                ("sales", "province", ("province",)),
                ("products", "product", ("product_id",)),
                ("products", "month_product", ("month_start", "product_id")),
                ("ranking", None, ("month_start", "posicion")),
            ):
                rows = [
                    row for row in families[family] if level is None or row["level"] == level
                ]
                keys = [tuple(row[key] for key in dimensions) for row in rows]
                with self.subTest(context=context_id, family=family, level=level):
                    self.assertEqual(len(keys), len(set(keys)))

    def test_narratives_match_every_context_and_source_snapshot(self):
        _, snapshot_id = snapshot(ROOT / "dw")
        self.assertEqual(b.STORIES["source_snapshot_id"], snapshot_id)
        stories = {row["context_id"]: row for row in b.STORIES["contexts"]}
        # Solo los contextos que los lotes no cambian (Corte original y 2024) tienen relato.
        fixed = {e.context.context_id for e in self.catalog if e.periodo in ("Corte original", "2024")}
        self.assertEqual(set(stories), fixed)
        for context_id in fixed:
            results = self.results[context_id]
            expected = notes_for(results)
            actual = {key: value for key, value in stories[context_id].items() if key != "context_id"}
            self.assertEqual(actual, expected)
            self.assertTrue(all(len(message) < 220 for message in actual.values()))

    def test_historical_findings_are_factual_not_navigation_advice(self):
        row = next(row for row in b.STORIES["contexts"] if row["context_id"] == "43d77e5c79ab8ccd")
        self.assertIn("dic 2024", row["panorama"])
        self.assertIn("28,4 M", row["panorama"])
        self.assertIn("37,3%", row["mercados_foco"])
        self.assertIn("-13,4%", row["mercados_cierre"])
        self.assertIn("12 de 21", row["productos"])
        self.assertIn("3.083 respuestas", row["nps_perfil"])
        for field in b.STORY_READERS.values():
            self.assertNotIn("Seguí con", row[field])
            self.assertNotIn("LEÉ", row[field])


if __name__ == "__main__":
    unittest.main()
