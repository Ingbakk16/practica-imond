"""Before/after acceptance of a daily batch, without BigQuery."""

from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "generator"))
from generate_daily import generate
from kpi_snapshot import compare, expected


def row(label, periodo, canal="Todos", provincia="Todas", pedidos=10, ventas="1000.00",
        respuestas=5, nps=20.0, sesiones=7, datos="2026-11-08"):
    return {"label": label, "periodo": periodo, "canal": canal, "provincia": provincia,
            "end_date": datos, "datos_hasta": datos, "pedidos": pedidos, "ventas_ars": ventas,
            "ticket_promedio_ars": float(Decimal(ventas) / pedidos) if pedidos else None,
            "clientes_compradores": 3, "respuestas": respuestas, "nps": nps, "sesiones": sesiones,
            "usuarios_activos": 4, "publicado_hasta": datos, "publication_id": "p0"}


class KpiSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        directory = Path(self.tmp.name) / "lote"
        generate(date(2026, 11, 9), 42, 100, directory)
        self.batch = expected(directory, Path(self.tmp.name) / "E.json")
        self.before = [row("H", "Histórico"), row("Y", "2026", respuestas=0, nps=None),
                       row("O", "Corte original"), row("Z", "2025")]

    def after(self, **changes):
        effect = self.batch["effect"]
        pedidos, ventas = int(effect["Todos|Todas|pedidos"]), Decimal(effect["Todos|Todas|ventas_ars"])
        rows = [row("H", "Histórico", pedidos=10 + pedidos, ventas=str(Decimal("1000.00") + ventas),
                    datos="2026-11-09"),
                row("Y", "2026", pedidos=10 + pedidos, ventas=str(Decimal("1000.00") + ventas),
                    respuestas=0, nps=None, datos="2026-11-09"),
                row("O", "Corte original"), row("Z", "2025")]
        for label, values in changes.items():
            next(r for r in rows if r["label"] == label).update(values)
        return rows

    def test_batch_is_computed_from_its_csvs(self):
        self.assertEqual(self.batch["date"], "2026-11-09")
        self.assertEqual(self.batch["effect"]["Todos|Todas|pedidos"], "100")
        self.assertEqual(self.batch["effect"].get("ONLINE|Todas|pedidos"), None, "lunes: solo tiendas")

    def test_exact_increment_and_unchanged_fixed_periods_are_accepted(self):
        self.assertEqual(compare(self.before, self.after(), self.batch), [])

    def test_missing_double_or_leaked_effects_fail(self):
        doubled = self.after(H={"pedidos": 210})
        self.assertTrue(any("Δpedidos" in f for f in compare(self.before, doubled, self.batch)))
        leaked = self.after(O={"pedidos": 11})
        self.assertTrue(any("fixed period changed" in f for f in compare(self.before, leaked, self.batch)))
        zero_nps = self.after(Y={"nps": 0.0})
        self.assertTrue(any("2026 NPS" in f for f in compare(self.before, zero_nps, self.batch)))

    def test_reprocess_must_not_change_numbers(self):
        once = self.after()
        again = [{**r, "publication_id": "p2"} for r in once]
        self.assertEqual(compare(once, again), [])
        again[0]["pedidos"] += 100
        self.assertEqual(compare(once, again), ["reprocess changed H"])


if __name__ == "__main__":
    unittest.main()
