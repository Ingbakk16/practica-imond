import csv
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

import duckdb

from analysis.hallazgos import bar_chart, charts
from calculate_metrics import FAMILIES, ROOT, Context, calculate, load_exports
from export_catalog import SEED_PATH, export_catalog, load_catalog, write_seed

ALL = "Histórico · Todos los canales · Todas las provincias"
ONLINE = "Histórico · ONLINE · Todas las provincias"
OFFLINE = "Histórico · OFFLINE · Todas las provincias"
Y2024 = "2024 · Todos los canales · Todas las provincias"
Y2025 = "2025 · Todos los canales · Todas las provincias"
Y2026 = "2026 · Todos los canales · Todas las provincias"
ORIGINAL = "Corte original · Todos los canales · Todas las provincias"
PERIODS = ("Histórico", "2024", "2025", "2026", "Corte original")


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def as_text(value):
    return "" if value is None else str(value)


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.con = duckdb.connect(":memory:")
        load_exports(cls.con, ROOT / "dw")
        cls.catalog = load_catalog(ROOT / "metrics" / "contextos.json")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name) / "catalogo"
        cls.snapshot_id = export_catalog(cls.con, cls.catalog, ROOT / "dw", cls.out)
        cls.by_label = {entry.label: entry.context for entry in cls.catalog}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        cls.con.close()

    def rows(self, family, context):
        return [row for row in read_csv(self.out / f"{family}.csv")
                if row["context_id"] == context.context_id]

    def total(self, family, label):
        return next(row for row in self.rows(family, self.by_label[label])
                    if row["level"] == "total")

    def write_catalog(self, contexts, version=1):
        path = Path(self.tmp.name) / f"catalog-{len(list(Path(self.tmp.name).iterdir()))}.json"
        path.write_text(json.dumps({"contract_version": version, "contexts": contexts}),
                        encoding="utf-8")
        return path

    def test_every_context_equals_its_own_calculation(self):
        for entry in self.catalog:
            label, context = entry.label, entry.context
            expected = calculate(self.con, context)
            for family in FAMILIES:
                with self.subTest(label=label, family=family):
                    actual = self.rows(family, context)
                    self.assertEqual(len(actual), len(expected[family]))
                    for remote, local in zip(actual, expected[family]):
                        self.assertEqual(remote["snapshot_id"], self.snapshot_id)
                        self.assertEqual({k: remote[k] for k in local},
                                         {k: as_text(v) for k, v in local.items()})

    def test_hallazgos_del_corte_original(self):
        figures = charts(self.out)
        for name, spec in figures.items():
            asset = ROOT / "assets" / "hallazgos" / f"{name}.svg"
            self.assertEqual(asset.read_text(encoding="utf-8"), bar_chart(*spec))

        sales = self.rows("sales", self.by_label[ORIGINAL])
        total = self.total("sales", ORIGINAL)
        self.assertEqual((total["ventas_ars"], total["pedidos"]), ("382410636.00", "10998"))
        months = {r["month_start"]: r for r in sales if r["level"] == "month"}
        for metric in ("ventas_ars", "pedidos"):
            self.assertEqual(max(months, key=lambda m: float(months[m][metric])), "2024-12-01")
        for month, millions, orders in [("2024-11-01", 18.75, "572"), ("2024-12-01", 28.45, "785")]:
            self.assertEqual(round(float(months[month]["ventas_ars"]) / 1e6, 2), millions)
            self.assertEqual(months[month]["pedidos"], orders)

        (_, channels, _), (_, wins, _) = figures["nps"], figures["productos"]
        self.assertEqual([(label, f"{nps:.1f}") for label, nps in channels],
                         [("ONLINE (n=1991)", "24.0"), ("OFFLINE (n=1092)", "40.9")])
        self.assertEqual(f"{channels[1][1] - channels[0][1]:.1f}", "16.9")
        self.assertEqual(wins, [("Sport B Bottle", 12), ("Classic A Bottle", 9)])
        self.assertEqual(len(months), 21)

    def test_contexts_table_identifies_each_selection(self):
        contexts = read_csv(self.out / "contexts.csv")
        self.assertEqual([row["label"] for row in contexts], list(self.by_label))
        self.assertEqual([row["orden"] for row in contexts],
                         [str(i) for i in range(1, len(contexts) + 1)])
        online = next(row for row in contexts if row["label"] == ONLINE)
        self.assertEqual((online["channels"], online["provinces"]), ("ONLINE", ""))
        self.assertEqual((online["periodo"], online["canal"], online["provincia"]),
                         ("Histórico", "ONLINE", "Todas"))
        self.assertEqual((online["end_date"], online["visible"]), ("", "true"),
                         "Histórico no declara fin: llega a la última fecha validada")
        selectors = {(r["periodo"], r["canal"], r["provincia"]) for r in contexts}
        self.assertEqual(len(selectors), len(contexts), "cada selección debe ser única")
        self.assertEqual(len(contexts), len(PERIODS) * 3 * 5)
        self.assertEqual({r["periodo"] for r in contexts if r["visible"] == "false"},
                         {"Corte original"})
        # El corte original conserva los ids del Histórico anterior (referencias y DAX).
        original = next(row for row in contexts if row["label"] == "Corte original · ONLINE · Todas las provincias")
        single = Context(date(2024, 1, 1), date(2025, 9, 30), channels=("ONLINE",))
        self.assertEqual(original["context_id"], single.context_id)
        by_label = {row["label"]: row["context_id"] for row in contexts}
        self.assertEqual((by_label[ORIGINAL], by_label[Y2024]),
                         ("43d77e5c79ab8ccd", "c5a765e075b7ac60"))

    def test_open_and_clipped_ends_follow_the_last_validated_date(self):
        later = load_catalog(ROOT / "metrics" / "contextos.json", data_until=date(2026, 11, 8))
        for before, after in zip(self.catalog, later):
            self.assertEqual(before.context.context_id, after.context.context_id,
                             "el id no cambia al avanzar la última fecha validada")
        ends = {entry.label: entry.context.end_date for entry in later}
        self.assertEqual((ends[ALL], ends[Y2025], ends[Y2026], ends[ORIGINAL], ends[Y2024]),
                         (date(2026, 11, 8), date(2025, 12, 31), date(2026, 11, 8),
                          date(2025, 9, 30), date(2024, 12, 31)))
        # En dw/ (corte 30/09/2025) 2026 todavía no tiene datos: rango vacío, no error.
        self.assertLess(self.by_label[Y2026].end_date, self.by_label[Y2026].start_date)

    def test_local_snapshot_keeps_original_references_and_empty_2026(self):
        for family in ("sales", "sessions", "nps", "products"):
            self.assertEqual({k: v for k, v in self.total(family, ALL).items() if k != "context_id"},
                             {k: v for k, v in self.total(family, ORIGINAL).items() if k != "context_id"})
        self.assertEqual((self.total("sales", Y2025)["ventas_ars"], self.total("sales", Y2025)["pedidos"]),
                         ("170630917.50", "4906"))
        empty = self.total("sales", Y2026)
        self.assertEqual((empty["pedidos"], empty["ventas_ars"], empty["ticket_promedio_ars"]),
                         ("0", "0.00", ""))
        self.assertEqual(self.total("nps", Y2026)["nps"], "")

    def test_historical_references(self):
        sales = self.total("sales", ALL)
        self.assertEqual((sales["ventas_ars"], sales["pedidos"]), ("382410636.00", "10998"))
        sessions = self.total("sessions", ALL)
        self.assertEqual(sessions["usuarios_identificados_activos"], "3077")
        self.assertEqual(self.total("nps", ALL)["respuestas"], "3083")

    def test_channel_contexts_keep_sessions_and_partition_sales(self):
        history = self.total("sessions", ALL)
        for label in (ONLINE, OFFLINE):
            row = self.total("sessions", label)
            self.assertEqual({k: v for k, v in row.items() if k != "context_id"},
                             {k: v for k, v in history.items() if k != "context_id"})
        orders = [int(self.total("sales", label)["pedidos"])
                  for label in (ONLINE, OFFLINE)]
        self.assertEqual(sum(orders), 10998)

    def test_distinct_buyers_are_not_additive_across_contexts(self):
        years = [int(self.total("sales", label)["clientes_compradores"])
                 for label in (Y2024, Y2025)]
        history = int(self.total("sales", ALL)["clientes_compradores"])
        self.assertLess(history, sum(years))

    def test_invalid_catalogs_are_rejected(self):
        base = {"label": "A", "start": "2024-01-01", "end": "2024-01-31"}
        cases = {
            "contract_version": ([base], 2),
            "al menos un contexto": ([], 1),
            "claves desconocidas": ([{**base, "canal": ["ONLINE"]}], 1),
            "Label repetido": ([base, {**base, "end": "2024-02-29"}], 1),
            "repite los parámetros": ([{**base, "channels": ["ONLINE", "OFFLINE"]},
                                       {**base, "label": "B",
                                        "channels": ["OFFLINE", "ONLINE", "ONLINE"]}], 1),
            "debe ser una lista": ([{**base, "channels": "ONLINE"}], 1),
            "falta label": ([{**base, "label": " "}], 1),
            "periodo inválido": ([{**base, "periodo": ""}], 1),
            "inválidos": ([{"label": "A", "start": "2024-01-01"}], 1),
            "anterior o igual": ([{**base, "start": "2024-02-01"}], 1),
            "visible debe ser": ([{**base, "visible": "no"}], 1),
        }
        for message, (contexts, version) in cases.items():
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                load_catalog(self.write_catalog(contexts, version))

    def test_unknown_filter_aborts_before_writing(self):
        catalog = load_catalog(self.write_catalog([
            {"label": "A", "start": "2024-01-01", "end": "2024-01-31"},
            {"label": "B", "start": "2024-01-01", "end": "2024-01-31", "provinces": ["XX"]},
        ]))
        out = Path(self.tmp.name) / "fallido"
        with self.assertRaisesRegex(ValueError, "Filtro desconocido"):
            export_catalog(self.con, catalog, ROOT / "dw", out)
        self.assertFalse(out.exists())

    def test_refuses_overwrite_and_source_overlap(self):
        with self.assertRaisesRegex(ValueError, "nueva o vacía"):
            export_catalog(self.con, self.catalog, ROOT / "dw", self.out)
        with self.assertRaisesRegex(ValueError, "solaparse"):
            export_catalog(self.con, self.catalog, ROOT / "dw", ROOT / "dw" / "catalogo")

    def test_committed_dbt_seed_matches_catalog(self):
        generated = Path(self.tmp.name) / "seed.csv"
        write_seed(self.catalog, generated)
        self.assertEqual(SEED_PATH.read_text(encoding="utf-8"),
                         generated.read_text(encoding="utf-8"),
                         "Regenerar con: python export_catalog.py --seed")

    def test_manifest_lists_contexts_and_scope(self):
        manifest = json.loads((self.out / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["snapshot_id"], self.snapshot_id)
        self.assertEqual([c["label"] for c in manifest["contexts"]], list(self.by_label))
        self.assertEqual(manifest["filter_scope"]["sessions"], ["date"])


if __name__ == "__main__":
    unittest.main()
