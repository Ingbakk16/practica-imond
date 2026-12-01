"""Presentation checks complement, but do not replace, Desktop inspection."""

import csv
import json
from pathlib import Path
import unittest

from powerbi import build_project as b
from powerbi.dashboard import PAGE_ORDER
from powerbi.warehouse import warehouse_relationships


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = b.project_files()
        cls.documents = {
            name: json.loads(text) for name, text in cls.files.items()
            if name.endswith(".json")
        }
        cls.visuals = [
            (name, value) for name, value in cls.documents.items()
            if name.endswith("/visual.json") and "/prototipo/" not in name
        ]

    def test_four_commercial_pages(self):
        metadata = self.documents[f"{b.REPORT}/definition/pages/pages.json"]
        self.assertEqual(PAGE_ORDER, ["panorama", "mercados", "productos", "experiencia"])
        self.assertEqual(metadata["pageOrder"], PAGE_ORDER)
        self.assertEqual(metadata["activePageName"], "panorama")
        self.assertFalse(any("/pages/prototipo/" in name for name in self.files))

    def test_all_visuals_fit_canvas_and_names_are_unique_per_page(self):
        seen = set()
        for path, visual in self.visuals:
            page = path.split("/pages/")[1].split("/")[0]
            key = page, visual["name"]
            self.assertNotIn(key, seen)
            seen.add(key)
            box = visual["position"]
            self.assertGreaterEqual(box["x"], 0)
            self.assertGreaterEqual(box["y"], 0)
            self.assertLessEqual(box["x"] + box["width"], 1440)
            self.assertLessEqual(box["y"] + box["height"], 900)

    def test_visuals_do_not_overlap(self):
        pages = {}
        for path, visual in self.visuals:
            pages.setdefault(path.split("/pages/")[1].split("/")[0], []).append(visual)
        for page, visuals in pages.items():
            for i, first in enumerate(visuals):
                for second in visuals[i + 1:]:
                    a, c = first["position"], second["position"]
                    overlap = (a["x"] < c["x"] + c["width"] and c["x"] < a["x"] + a["width"]
                               and a["y"] < c["y"] + c["height"] and c["y"] < a["y"] + a["height"])
                    self.assertFalse(overlap, f"{page}: {first['name']} / {second['name']}")

    def test_textboxes_do_not_inherit_chart_padding(self):
        for path, visual in self.visuals:
            if visual["visual"]["visualType"] != "textbox":
                continue
            padding = visual["visual"]["visualContainerObjects"]["padding"][0]["properties"]
            self.assertTrue(all(value == b.literal(0) for value in padding.values()), path)
            if visual["name"].endswith("_titulo"):
                self.assertGreaterEqual(visual["position"]["height"], 60)

    def test_native_display_units_not_literal_suffixes(self):
        by_name = {visual["name"]: visual for _, visual in self.visuals}
        for name, units in (
            ("panorama_ventas", 1_000_000), ("panorama_ticket", 1_000),
            ("panorama_activos", 1_000),
        ):
            item = by_name[name]["visual"]
            props = item["objects"]["labels"][0]["properties"]
            self.assertEqual(props["labelDisplayUnits"], b.literal(units))
            fmt = item["query"]["queryState"]["Values"]["projections"][0]["format"]
            self.assertNotIn('," K"', fmt)
            self.assertNotIn(',," M"', fmt)
        self.assertEqual(
            by_name["panorama_ventas_mes"]["visual"]["objects"]["valueAxis"][0]["properties"]["labelDisplayUnits"],
            b.literal(1_000_000),
        )
        self.assertEqual(
            by_name["panorama_activos_mes"]["visual"]["objects"]["valueAxis"][0]["properties"]["labelDisplayUnits"],
            b.literal(1_000),
        )

    def test_only_monthly_ranking_is_tabular(self):
        tables = [v["name"] for _, v in self.visuals if v["visual"]["visualType"] == "tableEx"]
        self.assertEqual(tables, ["productos_ranking"])
        for _, visual in self.visuals:
            self.assertNotIn("Relato ", json.dumps(visual))

    def test_all_columns_and_measures_resolve(self):
        from test_powerbi_project import walk

        for path, visual in self.visuals:
            for node in walk(visual):
                if not isinstance(node, dict):
                    continue
                self.assertNotIn("Aggregation", node)
                self.assertNotIn("NativeVisualCalculation", node)
                for kind in ("Column", "Measure"):
                    if kind not in node:
                        continue
                    field = node[kind]
                    source = field["Expression"]["SourceRef"]
                    if "Entity" not in source:
                        continue
                    table = source["Entity"]
                    names = {c[0] for c in b.ALL_TABLES[table]} if kind == "Column" else set(b.READERS.get(table, {}))
                    if table == "kpi_ranking" and kind == "Measure":
                        names.add("Color producto ranking")
                    if table == "kpi_contexts" and kind == "Measure":
                        names.update(b.STORY_READERS)
                    with self.subTest(path=path, field=field):
                        self.assertIn(field["Property"], names)

    def test_monthly_series_keep_months_without_data(self):
        series = [item for _, item in self.visuals if item["name"].endswith("_mes")]
        self.assertEqual(len(series), 6)
        for item in series:
            self.assertTrue(item["visual"]["query"]["queryState"]["Category"].get("showAll"), item["name"])
            if item["visual"]["visualType"] == "lineChart":
                axis = item["visual"]["objects"]["categoryAxis"][0]["properties"]
                self.assertEqual(axis.get("axisType"), b.literal("Categorical"), item["name"])
                # Power BI no baja de ~20 px por mes: 35 meses necesitan ≥ 1000 px.
                self.assertGreaterEqual(item["position"]["width"], 1000, item["name"])
                markers = item["visual"]["objects"]["lineStyles"][0]["properties"]["showMarker"]
                self.assertEqual(markers, b.literal(True), item["name"])
                projection = item["visual"]["query"]["queryState"]["Category"]["projections"][0]
                self.assertEqual(projection.get("format"), "MMM yyyy", item["name"])
        provinces = next(item for _, item in self.visuals if item["name"] == "mercados_provincias")
        self.assertNotIn("showAll", provinces["visual"]["query"]["queryState"]["Category"])

    def test_native_kpi_charts_are_measures_at_one_level(self):
        for path, item in self.visuals:
            if item["visual"]["visualType"] not in {"card", "lineChart", "clusteredBarChart", "columnChart"}:
                continue
            role = "Values" if item["visual"]["visualType"] == "card" else "Y"
            projections = item["visual"]["query"]["queryState"][role]["projections"]
            if all(p["field"]["Measure"]["Expression"]["SourceRef"]["Entity"] == "kpi_publication"
                   for p in projections if "Measure" in p["field"]):
                continue  # fecha de los datos: una sola fila, sin niveles
            self.assertTrue(all(
                "Measure" in projection["field"]
                for projection in item["visual"]["query"]["queryState"][role]["projections"]
            ))
            level_filters = [
                f for f in item["filterConfig"]["filters"]
                if f["field"]["Column"]["Property"] == "level"
            ]
            self.assertEqual(len(level_filters), 1)
            self.assertTrue(level_filters[0]["isLockedInViewMode"])

    def test_context_slicers_sync_and_do_not_offer_free_ranges(self):
        for page in PAGE_ORDER[:4]:
            selectors = [
                v["visual"] for path, v in self.visuals
                if f"/pages/{page}/" in path
                and v["visual"]["visualType"] == "advancedSlicerVisual"
                and "syncGroup" in v["visual"]
            ]
            self.assertEqual(len(selectors), 3)
            self.assertEqual(
                {s["syncGroup"]["groupName"] for s in selectors},
                {"contexto_periodo", "contexto_canal", "contexto_provincia"},
            )
            for selector in selectors:
                props = selector["objects"]["selection"][0]["properties"]
                self.assertEqual(props["singleSelect"], b.literal(True))
                self.assertEqual(props["strictSingleSelect"], b.literal(True))
                layout = selector["objects"]["layout"][0]["properties"]
                self.assertEqual(layout["orientation"], b.literal(2))
                outlines = {s["selector"]["id"]: s["properties"]["lineColor"]
                            for s in selector["objects"]["outline"]}
                self.assertNotEqual(outlines["default"], outlines["selection:selected"])
                for name in ("background", "accentBar"):
                    for state in selector["objects"][name]:
                        self.assertEqual(state["properties"]["show"], b.literal(False))

    def test_warehouse_has_all_columns_and_only_dimension_paths(self):
        self.assertEqual(len(b.WAREHOUSE_TABLES), 12)
        self.assertEqual(sum(map(len, b.WAREHOUSE_TABLES.values())), 108)
        for table, fields in b.WAREHOUSE_TABLES.items():
            with (b.ROOT.parent / "dw" / (table + ".csv")).open(newline="") as handle:
                self.assertEqual(next(csv.reader(handle)), [col[0] for col in fields])
        relations = list(warehouse_relationships(b.WAREHOUSE_TABLES))
        self.assertEqual(len(relations), 29)
        self.assertEqual(sum(not active for *_, active in relations), 3)
        for table, column, dimension, key, _ in relations:
            self.assertTrue(table.startswith("fact_"))
            self.assertTrue(dimension.startswith("dim_"))
            self.assertIn(key, {c[0] for c in b.WAREHOUSE_TABLES[dimension]})

    def test_product_filter_does_not_remove_ranking_competitors(self):
        relationships = self.files[f"{b.MODEL}/definition/relationships.tmdl"]
        self.assertIn("fromColumn: kpi_products.product_id", relationships)
        self.assertNotIn("fromColumn: kpi_ranking.product_id", relationships)
        ranking_path = f"{b.REPORT}/definition/pages/productos/visuals/productos_ranking/visual.json"
        ranking = self.documents[ranking_path]
        self.assertNotIn("filterConfig", ranking)
        fields = ranking["visual"]["query"]["queryState"]["Values"]["projections"]
        self.assertEqual([p["field"]["Column"]["Property"] for p in fields],
                         ["month_start", "posicion", "producto", "ventas_producto_ars"])
        self.assertEqual(ranking["visual"]["objects"]["total"][0]["properties"]["totals"], b.literal(False))
        self.assertIn("Color producto ranking", json.dumps(ranking))
        highlighted = {
            rule["selector"]["metadata"] for rule in ranking["visual"]["objects"]["values"]
            if "Color producto ranking" in json.dumps(rule)
            and rule.get("selector", {}).get("data") == [{"dataViewWildcard": {"matchingOption": 1}}]
        }
        self.assertEqual(highlighted, {p["queryRef"] for p in fields},
                         "row-level color needs a per-row selector on every column")
        self.assertNotIn("RANKX", b.RANKING_COLOR.upper())
        self.assertIn("HASONEVALUE ( kpi_contexts[context_id] )", b.RANKING_COLOR)
        self.assertIn("COUNTROWS ( kpi_ranking ) = 1", b.RANKING_COLOR)
        self.assertIn("BLANK ()", b.RANKING_COLOR)

    def test_product_default_exists_in_the_source(self):
        path = f"{b.REPORT}/definition/pages/productos/visuals/productos_filtro_name/visual.json"
        selector = self.documents[path]["visual"]["objects"]["general"][0]["properties"]
        condition = selector["filter"]["filter"]["Where"][0]["Condition"]["In"]
        default = condition["Values"][0][0]["Literal"]["Value"].strip("'")
        with (b.ROOT.parent / "dw/dim_product.csv").open(newline="") as handle:
            names = {row["name"] for row in csv.DictReader(handle)}
        self.assertIn(default, names)

    def test_theme_is_registered_and_has_no_external_resource(self):
        report = self.documents[f"{b.REPORT}/definition/report.json"]
        resource = report["resourcePackages"][0]["items"][0]
        self.assertEqual(resource["type"], "CustomTheme")
        theme_path = f"{b.REPORT}/StaticResources/RegisteredResources/{resource['path']}"
        theme = self.documents[theme_path]
        self.assertEqual(theme["name"], report["themeCollection"]["customTheme"]["name"])
        self.assertEqual(theme["foreground"], "#183D37")
        self.assertFalse(any("https://" in str(value) for value in theme.values()))


if __name__ == "__main__":
    unittest.main()
