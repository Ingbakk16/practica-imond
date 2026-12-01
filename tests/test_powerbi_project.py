"""Offline checks: these cannot certify Desktop rendering or refresh."""

import csv
import importlib.util
import json
import re
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("powerbi_build", ROOT / "powerbi/build_project.py")
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def walk(value):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


class PowerBIProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = BUILD.project_files()
        cls.json_files = {
            name: json.loads(text) for name, text in cls.files.items()
            if name.endswith((".json", ".pbip", ".pbir", ".pbism"))
        }
        core_names = {
            "panorama_filtro_periodo", "panorama_filtro_canal", "panorama_filtro_provincia",
            "panorama_ventas", "panorama_ticket", "panorama_ventas_mes", "mercados_ticket_mes",
        }
        cls.visuals = [value for name, value in cls.json_files.items()
                       if name.endswith("/visual.json") and value["name"] in core_names]
        cls.visual_pages = {value["name"]: name.split("/pages/")[1].split("/")[0]
                            for name, value in cls.json_files.items()
                            if name.endswith("/visual.json")}

    def test_generated_files_match_committed_prototype(self):
        for name, text in self.files.items():
            with self.subTest(name=name):
                self.assertEqual((ROOT / "powerbi" / name).read_text(encoding="utf-8"), text)

    def test_generator_is_deterministic(self):
        self.assertEqual(self.files, BUILD.project_files())

    def test_pbir_required_files_and_page_references_exist(self):
        definition = f"{BUILD.REPORT}/definition"
        for name in ("version.json", "report.json"):
            self.assertIn(f"{definition}/{name}", self.json_files)
        version = self.json_files[f"{definition}/version.json"]
        self.assertEqual(version["version"], "2.0.0")
        self.assertEqual(
            version["$schema"],
            BUILD.SCHEMA + "/definition/versionMetadata/1.0.0/schema.json",
        )
        pages = self.json_files[f"{definition}/pages/pages.json"]
        self.assertIn(pages["activePageName"], pages["pageOrder"])
        for page_name in pages["pageOrder"]:
            path = f"{definition}/pages/{page_name}/page.json"
            self.assertIn(path, self.json_files)
            self.assertEqual(self.json_files[path]["name"], page_name)

    def test_project_uses_relative_report_and_model_paths(self):
        pbip = self.json_files["EcoBottle.pbip"]
        report = ROOT / "powerbi" / pbip["artifacts"][0]["report"]["path"]
        reference = json.loads((report / "definition.pbir").read_text())
        model_path = reference["datasetReference"]["byPath"]["path"]
        self.assertFalse(Path(model_path).is_absolute())
        self.assertTrue((report / model_path / "definition.pbism").is_file())

    def test_kpi_tables_have_no_business_formulas_or_implicit_measures(self):
        # Seis familias de resultados más kpi_publication (fecha de los datos publicados).
        self.assertEqual(len(BUILD.TABLES), 7)
        for name, fields in BUILD.TABLES.items():
            text = self.files[f"{BUILD.MODEL}/definition/tables/{name}.tmdl"]
            self.assertEqual(text.count("\n\tcolumn "), len(fields))
            self.assertEqual(text.count("summarizeBy: none"), len(fields))
            expected_measures = len(BUILD.READERS.get(name, {})) + (name == "kpi_ranking")
            if name == "kpi_contexts":
                expected_measures += len(BUILD.STORY_READERS)
            self.assertEqual(text.count("\n\tmeasure "), expected_measures)
            for forbidden in (
                "Table.Group", "Table.AddColumn", "Table.NestedJoin",
                "Table.ReplaceValue", "Value.NativeQuery", "DateTime.LocalNow",
            ):
                self.assertNotIn(forbidden, text)
            for field, _, description in fields:
                self.assertTrue(description)
                self.assertIn(f"sourceColumn: {field}", text)
        model = self.files[f"{BUILD.MODEL}/definition/model.tmdl"]
        self.assertIn("discourageImplicitMeasures", model)
        self.assertIn("__PBI_TimeIntelligenceEnabled = 0", model)

    def test_relationships_are_five_active_single_direction_paths(self):
        text = self.files[f"{BUILD.MODEL}/definition/relationships.tmdl"]
        blocks = text.strip().split("\n\n")
        context_blocks = [block for block in blocks if "toColumn: kpi_contexts.context_id" in block]
        self.assertEqual(len(context_blocks), 5)
        self.assertEqual(text.count("toColumn: kpi_contexts.context_id"), 5)
        for block in blocks:
            self.assertIn("fromCardinality: many", block)
            self.assertIn("toCardinality: one", block)
            self.assertIn("crossFilteringBehavior: oneDirection", block)

    def test_projections_reference_existing_columns_without_aggregation(self):
        forbidden = {
            "Aggregation", "Min", "Max", "Percentile",
            "Arithmetic", "NativeVisualCalculation",
        }
        for visual in self.visuals:
            for node in walk(visual):
                if not isinstance(node, dict):
                    continue
                self.assertFalse(forbidden.intersection(node))
                if "Column" in node:
                    col = node["Column"]
                    source = col["Expression"]["SourceRef"]
                    if "Entity" in source:
                        names = {c[0] for c in BUILD.TABLES[source["Entity"]]}
                        self.assertIn(col["Property"], names)
                if "Measure" in node:
                    measure = node["Measure"]
                    table = measure["Expression"]["SourceRef"]["Entity"]
                    self.assertIn(measure["Property"], BUILD.READERS[table])

    def test_only_guarded_readers_are_defined(self):
        self.assertEqual(sum(map(len, BUILD.READERS.values())), 18)
        self.assertEqual(set(BUILD.READERS["kpi_publication"].values()), {"etiqueta", "etiqueta_nps"})
        self.assertEqual(BUILD.READERS["kpi_sales"]["Mostrar ventas ARS"], "ventas_ars")
        self.assertEqual(BUILD.READERS["kpi_sales"]["Mostrar ticket ARS"], "ticket_promedio_ars")
        for table, readers in BUILD.READERS.items():
            text = self.files[f"{BUILD.MODEL}/definition/tables/{table}.tmdl"]
            for name, field in readers.items():
                guard = (f"    COUNTROWS ( {table} ) = 1,\n" if table == "kpi_publication" else
                         "    HASONEVALUE ( kpi_contexts[context_id] )\n"
                         f"        && COUNTROWS ( {table} ) = 1,\n")
                expression = (
                    "IF (\n" + guard +
                    f"    SELECTEDVALUE ( {table}[{field}] ),\n"
                    "    BLANK ()\n"
                    ")"
                )
                self.assertEqual(BUILD.reader_expression(table, field), expression)
                serialized = "\n".join("\t\t\t" + line for line in expression.splitlines())
                self.assertIn(f"\tmeasure '{name}' =\n{serialized}", text)
                for forbidden in ("SUM(", "SUMX(", "AVERAGE(", "DIVIDE(", "RANKX(", "CALCULATE(", "COALESCE("):
                    self.assertNotIn(forbidden, expression.replace(" ", ""))
        with self.assertRaises(ValueError):
            BUILD.reader_projection("kpi_sales", "Ventas recalculadas")

    def test_native_value_roles_use_readers_not_raw_columns(self):
        for item in self.visuals:
            kind = item["visual"]["visualType"]
            if kind not in {"card", "lineChart"}:
                continue
            role = "Values" if kind == "card" else "Y"
            fields = item["visual"]["query"]["queryState"][role]["projections"]
            self.assertEqual(len(fields), 1)
            self.assertIn("Measure", fields[0]["field"])

    def test_import_partitions_keep_interactions_off_bigquery(self):
        for table in BUILD.TABLES:
            text = self.files[f"{BUILD.MODEL}/definition/tables/{table}.tmdl"]
            self.assertEqual(text.count("mode: import"), 1)
            self.assertNotIn("directQuery", text)

    def test_slicers_have_single_selection_and_existing_defaults(self):
        slicers = [v for v in self.visuals if v["visual"]["visualType"] == "advancedSlicerVisual"]
        self.assertEqual(len(slicers), 3)
        defaults = {}
        for item in slicers:
            objects = item["visual"]["objects"]
            selection = objects["selection"][0]["properties"]
            self.assertEqual(selection["singleSelect"], BUILD.literal(True))
            self.assertEqual(selection["strictSingleSelect"], BUILD.literal(True))
            self.assertEqual(selection["selectAllCheckboxEnabled"], BUILD.literal(False))
            condition = objects["general"][0]["properties"]["filter"]["filter"]["Where"][0]["Condition"]["In"]
            field = condition["Expressions"][0]["Column"]["Property"]
            defaults[field] = condition["Values"][0][0]["Literal"]["Value"].strip("'")
        with (ROOT / "dbt/seeds/kpi_context_catalog.csv").open(newline="") as handle:
            rows = list(csv.DictReader(handle))
        matches = [row for row in rows if all(row[key] == val for key, val in defaults.items())]
        self.assertEqual(len(matches), 1)
        # «Histórico» abierto: id estable aunque avance la última fecha validada.
        self.assertEqual(matches[0]["context_id"], "96718acda145e3a2")
        self.assertEqual((matches[0]["periodo"], matches[0]["end_date"]), ("Histórico", ""))

    def test_card_and_series_levels_are_separate(self):
        cards = [v for v in self.visuals if v["visual"]["visualType"] == "card"]
        series = [v for v in self.visuals if v["visual"]["visualType"] == "lineChart"]
        self.assertEqual(len(cards), 2)
        self.assertEqual(len(series), 2)
        for item in cards + series:
            selected = item["filterConfig"]["filters"][0]
            self.assertTrue(selected["isLockedInViewMode"])
            self.assertTrue(selected["isHiddenInViewMode"])
            condition = selected["filter"]["Where"][0]["Condition"]["In"]
            self.assertEqual(
                condition["Values"][0][0]["Literal"]["Value"],
                "'total'" if item in cards else "'month'",
            )
        for item in series:
            sort = item["visual"]["query"]["sortDefinition"]["sort"]
            self.assertEqual(sort, [{
                "field": BUILD.column("kpi_sales", "month_start"), "direction": "Ascending",
            }])

    def test_series_cannot_filter_cards_or_slicers(self):
        for source in self.visuals:
            if source["visual"]["visualType"] == "advancedSlicerVisual":
                continue
            page = self.visual_pages[source["name"]]
            page_path = f"{BUILD.REPORT}/definition/pages/{page}/page.json"
            interactions = self.json_files[page_path]["visualInteractions"]
            for target in self.visuals:
                if target is not source and self.visual_pages[target["name"]] == page:
                    self.assertIn({
                        "source": source["name"], "target": target["name"], "type": "NoFilter",
                    }, interactions)

    def test_visual_acceptance_not_claimed_from_schema_checks(self):
        readme = (ROOT / "powerbi/README.md").read_text()
        cited = set(re.findall(r"service-\d+", readme))
        self.assertTrue(cited, "visual acceptance must cite rendered captures")
        for name in cited:
            self.assertTrue(any((ROOT / "powerbi/evidencias").glob(name + "-*")), name)
        page_path = f"{BUILD.REPORT}/definition/pages/panorama/page.json"
        self.assertIn("Resumen", self.json_files[page_path]["displayName"])

    def test_builder_rejects_overwriting_desktop_edits(self):
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as directory:
            command = [sys.executable, str(ROOT / "powerbi/build_project.py"), "--output", directory]
            subprocess.run(command, check=True, capture_output=True)
            path = Path(directory) / "EcoBottle.pbip"
            path.write_text("user edit\n")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("No se sobrescribe", result.stderr)
            self.assertEqual(path.read_text(), "user edit\n")


if __name__ == "__main__":
    unittest.main()
