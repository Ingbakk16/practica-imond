from collections import Counter
import json
from pathlib import Path
import re
import tempfile
import unittest

import duckdb

from calculate_metrics import FAMILIES, ROOT, load_exports
from dashboard.build_dashboard import OUTPUT, TEMPLATE, collect, render
from export_catalog import export_catalog, load_catalog


def embedded(html):
    match = re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(match[1])


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog_path = ROOT / "metrics" / "contextos.json"
        cls.html = render(collect(ROOT / "dw", cls.catalog_path))
        cls.data = embedded(cls.html)

    def test_committed_dashboard_is_up_to_date(self):
        self.assertEqual(OUTPUT.read_text(encoding="utf-8"), self.html,
                         "Regenerar con: python dashboard/build_dashboard.py")

    def test_embedded_rows_match_the_sql_catalog(self):
        with tempfile.TemporaryDirectory() as tmp, duckdb.connect(":memory:") as con:
            load_exports(con, ROOT / "dw")
            out = Path(tmp) / "catalogo"
            export_catalog(con, load_catalog(self.catalog_path), ROOT / "dw", out)
            for family in FAMILIES:
                block = self.data["familias"][family]
                with (out / f"{family}.csv").open(encoding="utf-8") as stream:
                    header, *lines = stream.read().splitlines()
                columns = header.split(",")
                expected = Counter()
                for line in lines:
                    row = dict(zip(columns, line.split(",")))
                    expected[(row["context_id"], tuple(row[c] for c in block["cols"]))] += 1
                actual = Counter()
                for context_id, rows in block["rows"].items():
                    for row in rows:
                        values = tuple("" if v is None else self.as_csv(c, v)
                                       for c, v in zip(block["cols"], row))
                        actual[(context_id, values)] += 1
                with self.subTest(family=family):
                    self.assertEqual(actual, expected)

    @staticmethod
    def as_csv(column, value):
        if isinstance(value, float) and column.endswith("_ars") and not column.startswith("ticket"):
            return f"{value:.2f}"
        return str(value)

    def test_every_filter_combination_has_one_context(self):
        keys = Counter((c["periodo"], c["canal"], c["provincia"]) for c in self.data["contextos"])
        self.assertEqual(len(keys), 3 * 3 * 5)
        self.assertEqual(set(keys.values()), {1})
        self.assertEqual({k[0] for k in keys}, {"Histórico", "2024", "2025"})

    def test_reference_totals(self):
        historico = next(c["id"] for c in self.data["contextos"]
                         if (c["periodo"], c["canal"], c["provincia"]) == ("Histórico", "Todos", "Todas"))
        sales = self.data["familias"]["sales"]
        total = next(dict(zip(sales["cols"], r)) for r in sales["rows"][historico] if r[0] == "total")
        self.assertEqual((total["ventas_ars"], total["pedidos"]), (382410636.0, 10998))
        self.assertEqual((self.data["meta"]["desde"], self.data["meta"]["hasta"]),
                         ("2024-01-01", "2025-09-30"))
        titles = [h["titulo"] for h in self.data["hallazgos"]]
        self.assertEqual(titles, ["El pico de ventas fue diciembre de 2024",
                                  "OFFLINE supera a ONLINE en NPS por 16,9 puntos",
                                  "Sport B Bottle lidera 12 de 21 meses"])

    def test_page_is_self_contained(self):
        self.assertNotRegex(self.html, r"<script[^>]+src=")
        self.assertNotRegex(self.html, r"<link[^>]+stylesheet")
        urls = set(re.findall(r"https?://[^\s\"'<>)]+", self.html))
        self.assertEqual(urls, {"http://www.w3.org/2000/svg"})

    def test_template_ids_are_unique(self):
        ids = re.findall(r'\sid="([^"]+)"', TEMPLATE.read_text(encoding="utf-8"))
        self.assertEqual([i for i, n in Counter(ids).items() if n > 1], [])


if __name__ == "__main__":
    unittest.main()
