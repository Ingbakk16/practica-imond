from collections import Counter
from datetime import date
import json
from pathlib import Path
import re
import tempfile
import unittest

import duckdb

from calculate_metrics import HISTORICAL_END, HISTORICAL_START, ROOT, Context, calculate, load_exports
from dashboard.build_dashboard import (
    DROP, MONTHLY_LEVELS, OUTPUT, RANGE_LEVELS, TEMPLATE, TOP_N, collect, month_end, plain, render,
)
from export_catalog import export_catalog, load_catalog


def embedded(html):
    match = re.search(r'<script id="datos" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(match[1])


def rows(block, key):
    return [dict(zip(block["cols"], row)) for row in block["rows"][key]]


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog_path = ROOT / "metrics" / "contextos.json"
        cls.html = render(collect(ROOT / "dw", cls.catalog_path))
        cls.data = embedded(cls.html)
        cls.meses = [date.fromisoformat(m) for m in cls.data["meses"]]
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def expected(self, context, family, levels, drop):
        result = calculate(self.con, context)[family]
        return [{c: plain(v) for c, v in r.items() if c not in DROP and c not in drop}
                for r in result if levels is None or r.get("level") in levels]

    def test_committed_dashboard_is_up_to_date(self):
        self.assertEqual(OUTPUT.read_text(encoding="utf-8"), self.html,
                         "Regenerar con: python dashboard/build_dashboard.py")

    def test_monthly_rows_match_the_sql(self):
        for key in self.data["mensual"]["sales"]["rows"]:
            channel, province = key.split("|")
            context = Context(HISTORICAL_START, HISTORICAL_END,
                              channels=() if channel == "Todos" else (channel,),
                              provinces=() if province == "Todas" else (province,), top_n=TOP_N)
            for family, levels in MONTHLY_LEVELS.items():
                with self.subTest(key=key, family=family):
                    self.assertEqual(rows(self.data["mensual"][family], key),
                                     self.expected(context, family, levels, {"level"}))

    def test_range_totals_match_the_sql(self):
        last = len(self.meses) - 1
        samples = [(i, j, "Todos", "Todas") for i in range(0, last + 1, 4) for j in range(i, last + 1, 5)]
        samples += [(i, j, channel, province) for i, j in ((0, last), (11, 11), (12, last))
                    for channel in ("Todos", "ONLINE", "OFFLINE")
                    for province in ("Todas", "BA", "CBA", "SF", "MZA")]
        for i, j, channel, province in samples:
            context = Context(self.meses[i], month_end(self.meses[j]),
                              channels=() if channel == "Todos" else (channel,),
                              provinces=() if province == "Todas" else (province,), top_n=TOP_N)
            keys = {"sales": f"{i}.{j}.{channel}.{province}", "products": f"{i}.{j}.{channel}.{province}",
                    "nps": f"{i}.{j}.{channel}", "sessions": f"{i}.{j}"}
            for family, levels in RANGE_LEVELS.items():
                drop = {"month_start"} | ({"level"} if levels == {"total"} else set())
                with self.subTest(range=(i, j, channel, province), family=family):
                    self.assertEqual(rows(self.data["rangos"][family], keys[family]),
                                     self.expected(context, family, levels, drop))

    def test_every_slider_position_has_its_rows(self):
        ranges = len(self.meses) * (len(self.meses) + 1) // 2
        self.assertEqual(len(self.meses), 21)
        expected = {"sales": ranges * 3 * 5, "products": ranges * 3 * 5, "nps": ranges * 3, "sessions": ranges}
        for family, count in expected.items():
            with self.subTest(family=family):
                self.assertEqual(len(self.data["rangos"][family]["rows"]), count)
        self.assertEqual(len(self.data["mensual"]["sales"]["rows"]), 3 * 5)

    def test_slider_presets_match_the_catalog_periods(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "catalogo"
            export_catalog(self.con, load_catalog(self.catalog_path), ROOT / "dw", out)
            with (out / "contexts.csv").open(encoding="utf-8") as stream:
                header, *lines = stream.read().splitlines()
            contexts = [dict(zip(header.split(","), line.split(","))) for line in lines]
            with (out / "sales.csv").open(encoding="utf-8") as stream:
                header, *lines = stream.read().splitlines()
            sales = {}
            for line in lines:
                row = dict(zip(header.split(","), line.split(",")))
                if row["level"] == "total":
                    sales[row["context_id"]] = (float(row["ventas_ars"]), int(row["pedidos"]))
        starts = {m.isoformat(): i for i, m in enumerate(self.meses)}
        ends = {month_end(m).isoformat(): i for i, m in enumerate(self.meses)}
        for c in contexts:
            key = f"{starts[c['start_date']]}.{ends[c['end_date']]}.{c['canal']}.{c['provincia']}"
            total = next(r for r in rows(self.data["rangos"]["sales"], key) if r["level"] == "total")
            with self.subTest(periodo=c["periodo"], canal=c["canal"], provincia=c["provincia"]):
                self.assertEqual((total["ventas_ars"], total["pedidos"]), sales[c["context_id"]])

    def test_reference_totals(self):
        last = len(self.meses) - 1
        total = next(r for r in rows(self.data["rangos"]["sales"], f"0.{last}.Todos.Todas") if r["level"] == "total")
        self.assertEqual((total["ventas_ars"], total["pedidos"]), (382410636, 10998))
        sessions = rows(self.data["rangos"]["sessions"], f"0.{last}")[0]
        self.assertEqual(sessions["usuarios_activos"], 73828)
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
