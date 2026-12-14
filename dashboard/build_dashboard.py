#!/usr/bin/env python3
"""Genera el tablero comercial en un único HTML autocontenido.

Los KPIs se calculan en SQL (DuckDB) con export_catalog.py sobre los CSV de
dw/. Este script solo empaqueta esos resultados como JSON dentro de la página:
el JavaScript del tablero elige la fila que corresponde a los filtros y la
dibuja, sin recalcular métricas de negocio.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
import json
import re
from pathlib import Path
import sys
import tempfile

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.hallazgos import charts  # noqa: E402
from calculate_metrics import FAMILIES, FILTER_SCOPE, load_exports  # noqa: E402
from export_catalog import export_catalog, load_catalog  # noqa: E402

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.html"
OUTPUT = HERE / "index.html"
PLACEHOLDER = "/*__DATOS__*/null"
DROP = {"context_id", "snapshot_id", "cobertura"}
TEXT_COLUMNS = {"level", "month_start", "province", "producto", "destacado"}


def read_csv(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def value(column, text):
    if text == "":
        return None
    if column in TEXT_COLUMNS:
        return text
    number = Decimal(text)
    return int(number) if number == number.to_integral_value() and "." not in text else float(number)


def family(directory: Path, name: str):
    rows = read_csv(directory / f"{name}.csv")
    columns = [c for c in rows[0] if c not in DROP]
    by_context = {}
    for row in rows:
        by_context.setdefault(row["context_id"], []).append(
            [value(c, row[c]) for c in columns])
    return {"cols": columns, "rows": by_context}


def es_number(amount, decimals=1):
    text = f"{amount:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre")


def month_name(year_month):
    year, month = year_month.split("-")
    return f"{MESES[int(month) - 1]} de {year}"


def hallazgos(directory: Path):
    figures = charts(directory)
    _, months, _ = figures["ventas"]
    peak_month, peak_millions = max(months, key=lambda item: item[1])
    _, channels, _ = figures["nps"]
    (_, online), (_, offline) = channels
    respuestas = {label.split()[0]: int(re.search(r"n=(\d+)", label)[1]) for label, _ in channels}
    _, wins, _ = figures["productos"]
    total_months = sum(count for _, count in wins)
    leader, leader_wins = wins[0]
    return [
        {
            "titulo": "El pico de ventas fue " + month_name(peak_month),
            "texto": (f"El mes más alto del corte vendió ARS {es_number(peak_millions, 2)} millones. "
                      "Hay un solo ciclo anual completo, así que sirve para dimensionar "
                      "capacidad, no para asegurar que el pico se repita."),
            "seccion": "ventas",
        },
        {
            "titulo": (f"{'OFFLINE' if offline >= online else 'ONLINE'} supera a "
                       f"{'ONLINE' if offline >= online else 'OFFLINE'} en NPS por "
                       f"{es_number(abs(offline - online))} puntos"),
            "texto": (f"ONLINE: {es_number(online)} sobre {es_number(respuestas['ONLINE'], 0)} respuestas; "
                      f"OFFLINE: {es_number(offline)} sobre {es_number(respuestas['OFFLINE'], 0)}. "
                      "Se observa a quienes respondieron: la brecha no "
                      "identifica una causa y merece entrevistas a detractores de ambos canales."),
            "seccion": "nps",
        },
        {
            "titulo": f"{leader} lidera {leader_wins} de {total_months} meses",
            "texto": ("Se cuenta el primer puesto del ranking mensual por ventas de líneas "
                      "(sin IVA ni envío). Liderar en facturación no implica vender más "
                      "unidades: comparar también las unidades antes de decidir reposición."),
            "seccion": "productos",
        },
    ]


def dimension(name, key, label):
    return [{"code": row[key], "name": row[label]}
            for row in read_csv(ROOT / "dw" / f"dim_{name}.csv")
            if not row[key].startswith("-") and row[key] not in ("", "N/A")]


def collect(dw: Path, catalog_path: Path):
    catalog = load_catalog(catalog_path)
    with tempfile.TemporaryDirectory() as tmp, duckdb.connect(":memory:") as con:
        load_exports(con, dw)
        out = Path(tmp) / "catalogo"
        snapshot_id = export_catalog(con, catalog, dw, out)
        contexts = read_csv(out / "contexts.csv")
        data = {
            "meta": {
                "snapshot_id": snapshot_id,
                "desde": min(r["start_date"] for r in contexts),
                "hasta": max(r["end_date"] for r in contexts),
                "top_n": int(contexts[0]["top_n"]),
                "alcance": FILTER_SCOPE,
            },
            "canales": dimension("channel", "code", "name"),
            "provincias": dimension("province", "code", "name"),
            "productos": dimension("product", "product_id", "name"),
            "contextos": [{"id": r["context_id"], "periodo": r["periodo"], "canal": r["canal"],
                           "provincia": r["provincia"]} for r in contexts],
            "familias": {name: family(out, name) for name in FAMILIES},
            "hallazgos": hallazgos(out),
        }
    return data


def render(data):
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"La plantilla debe contener una vez {PLACEHOLDER}.")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    payload = payload.replace("</", "<\\/")
    return template.replace(PLACEHOLDER, payload)


def main():
    parser = argparse.ArgumentParser(description="Genera dashboard/index.html desde los CSV de dw/.")
    parser.add_argument("--dw", type=Path, default=ROOT / "dw")
    parser.add_argument("--catalog", type=Path, default=ROOT / "metrics" / "contextos.json")
    parser.add_argument("--out", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true",
                        help="No escribe: falla si el HTML versionado no coincide con los datos.")
    args = parser.parse_args()
    try:
        html = render(collect(args.dw, args.catalog))
    except (ValueError, OSError, duckdb.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    if args.check:
        if not args.out.exists() or args.out.read_text(encoding="utf-8") != html:
            parser.exit(1, "El tablero no está actualizado: ejecutar python dashboard/build_dashboard.py\n")
        print("Tablero actualizado.")
        return
    args.out.write_text(html, encoding="utf-8")
    print(f"Tablero generado en {args.out} ({len(html.encode()) // 1024} KB)")


if __name__ == "__main__":
    main()
