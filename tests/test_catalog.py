import csv
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

import duckdb

from calculate_metrics import FAMILIES, ROOT, Context, calculate, load_exports
from export_catalog import SEED_PATH, export_catalog, load_catalog, write_seed

ALL = "Histórico · Todos los canales · Todas las provincias"
ONLINE = "Histórico · ONLINE · Todas las provincias"
OFFLINE = "Histórico · OFFLINE · Todas las provincias"
Y2024 = "2024 · Todos los canales · Todas las provincias"
Y2025 = "2025 (ene–sep) · Todos los canales · Todas las provincias"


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

    def test_contexts_table_identifies_each_selection(self):
        contexts = read_csv(self.out / "contexts.csv")
        self.assertEqual([row["label"] for row in contexts], list(self.by_label))
        self.assertEqual([row["orden"] for row in contexts],
                         [str(i) for i in range(1, len(contexts) + 1)])
        online = next(row for row in contexts if row["label"] == ONLINE)
        self.assertEqual((online["channels"], online["provinces"]), ("ONLINE", ""))
        self.assertEqual((online["periodo"], online["canal"], online["provincia"]),
                         ("Histórico", "ONLINE", "Todas"))
        selectors = {(r["periodo"], r["canal"], r["provincia"]) for r in contexts}
        self.assertEqual(len(selectors), len(contexts), "cada selección debe ser única")
        self.assertEqual(len(contexts), 3 * 3 * 5)
        single = Context(date(2024, 1, 1), date(2025, 9, 30), channels=("ONLINE",))
        self.assertEqual(online["context_id"], single.context_id)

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
