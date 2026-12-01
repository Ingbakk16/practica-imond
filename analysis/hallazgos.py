"""Genera los gráficos del corte original desde la salida de export_catalog.py."""

import argparse
import csv
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape


def rows(directory, family):
    with (directory / f"{family}.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def charts(directory):
    contexts = {r["canal"]: r["context_id"] for r in rows(directory, "contexts")
                if r["periodo"] == "Corte original" and r["provincia"] == "Todas"}
    sales = [(r["month_start"][:7], Decimal(r["ventas_ars"]))
             for r in rows(directory, "sales")
             if r["context_id"] == contexts["Todos"] and r["level"] == "month"]
    nps = {r["context_id"]: r for r in rows(directory, "nps") if r["level"] == "total"}
    channels = []
    for channel in ("ONLINE", "OFFLINE"):
        row = nps[contexts[channel]]
        channels.append((f'{channel} (n={row["respuestas"]})', Decimal(row["nps"])))
    wins = Counter(r["producto"] for r in rows(directory, "ranking")
                   if r["context_id"] == contexts["Todos"] and r["posicion"] == "1")
    return {
        "ventas": ("Ventas mensuales · millones de ARS", [(m, v / 10**6) for m, v in sorted(sales)], 2),
        "nps": ("NPS por canal · puntos", channels, 1),
        "productos": ("Meses en primer lugar por ventas de líneas", wins.most_common(), 0),
    }


def bar_chart(title, data, decimals):
    height = 60 + 25 * len(data)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 620 {height}" role="img">',
             f'<title>{escape(title)}</title>', '<rect width="100%" height="100%" fill="white"/>',
             '<g font-family="sans-serif" fill="#173544">',
             f'<text x="12" y="26" font-size="20">{escape(title)}</text>']
    maximum = max(value for _, value in data)
    for i, (label, value) in enumerate(data):
        y = 54 + i * 25
        width = 360 * value / maximum
        number = f"{value:.{decimals}f}".replace(".", ",")
        parts.extend([f'<text x="12" y="{y}">{escape(label)}</text>',
                      f'<rect x="165" y="{y-14}" width="{width:.2f}" height="15" fill="#207466"/>',
                      f'<text x="{173+width:.2f}" y="{y}">{number}</text>'])
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalogo", type=Path)
    args = parser.parse_args()
    output = Path(__file__).resolve().parents[1] / "assets" / "hallazgos"
    output.mkdir(exist_ok=True)
    for name, spec in charts(args.catalogo).items():
        (output / f"{name}.svg").write_text(bar_chart(*spec), encoding="utf-8")
