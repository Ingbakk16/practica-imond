#!/usr/bin/env python3
"""Genera el tablero comercial en un único HTML autocontenido.

Los KPIs se calculan en SQL (DuckDB) con las consultas de metrics/ sobre los CSV
de dw/. Este script solo empaqueta esos resultados como JSON dentro de la página:
el JavaScript del tablero elige la fila que corresponde a los filtros y la
dibuja, sin recalcular métricas de negocio.

- «mensual»: filas por mes (y el ranking) del corte completo, una por combinación
  de canal y provincia. El slider de fechas solo recorta qué meses se muestran:
  con meses completos, la fila de un mes no depende del rango elegido.
- «rangos»: totales de cada rango de meses que permite el slider, calculados con
  el mismo SQL. Los distintos y los cocientes no se pueden sumar entre meses.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import date, timedelta
from decimal import Decimal
import json
import re
from pathlib import Path
import sys
import tempfile
import threading

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.hallazgos import charts  # noqa: E402
from calculate_metrics import (  # noqa: E402
    FILTER_SCOPE, HISTORICAL_END, HISTORICAL_START, Context, calculate_family, load_exports, snapshot,
)
from export_catalog import export_catalog, load_catalog  # noqa: E402

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template.html"
OUTPUT = HERE / "index.html"
PLACEHOLDER = "/*__DATOS__*/null"
TOP_N = 5
# Niveles que usa el tablero de cada familia.
MONTHLY_LEVELS = {"sales": {"month"}, "sessions": {"month"}, "nps": {"month"},
                  "products": {"month_product"}, "ranking": None}
RANGE_LEVELS = {"sales": {"total", "province"}, "sessions": {"total"}, "nps": {"total"},
                "products": {"total", "product"}}
# Dimensiones que definen la clave de cada familia en «rangos»: las que filtran.
RANGE_KEYS = {family: [d for d in ("channel", "province") if d in FILTER_SCOPE[family]]
              for family in RANGE_LEVELS}
# Columnas que no se embeben: la cobertura es siempre «completa» con meses enteros,
# el nombre del producto está en «productos» y el nivel es único donde se quita.
DROP = {"cobertura", "producto", "destacado"}


def read_csv(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def plain(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def pack(rows_by_key, levels, drop=()):
    """Convierte {clave: [dict]} en {cols, rows} sin repetir nombres de columna."""
    columns = None
    packed = {}
    for key, rows in rows_by_key.items():
        rows = [r for r in rows if levels is None or r.get("level") in levels]
        if columns is None and rows:
            columns = [c for c in rows[0] if c not in DROP and c not in drop]
        packed[key] = [[plain(r[c]) for c in columns] for r in rows]
    return {"cols": columns, "rows": packed}


def months():
    month, result = HISTORICAL_START, []
    while month <= HISTORICAL_END:
        result.append(month)
        month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return result


def month_end(month):
    following = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return min(following - timedelta(days=1), HISTORICAL_END)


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
    channels = [c["code"] for c in dimension("channel", "code", "name")]
    provinces = [p["code"] for p in dimension("province", "code", "name")]
    meses = months()
    with tempfile.TemporaryDirectory() as tmp, duckdb.connect(":memory:") as con:
        load_exports(con, dw)
        out = Path(tmp) / "catalogo"
        export_catalog(con, catalog, dw, out)
        local = threading.local()

        def run(task):
            group, key, context = task
            if not hasattr(local, "cursor"):
                local.cursor = con.cursor()
            return group, key, calculate_family(local.cursor, group[2:], context)

        def context(start, end, channel, province):
            return Context(start, end, channels=(channel,) if channel else (),
                           provinces=(province,) if province else (), top_n=TOP_N)

        tasks = []
        for channel in [None, *channels]:
            for province in [None, *provinces]:
                key = f"{channel or 'Todos'}|{province or 'Todas'}"
                full = context(HISTORICAL_START, HISTORICAL_END, channel, province)
                tasks += [("m:" + family, key, full) for family in MONTHLY_LEVELS]
        for i, first in enumerate(meses):
            for j in range(i, len(meses)):
                for family, dims in RANGE_KEYS.items():
                    for channel in [None, *channels] if "channel" in dims else [None]:
                        for province in [None, *provinces] if "province" in dims else [None]:
                            key = ".".join([str(i), str(j)]
                                           + ([channel or "Todos"] if "channel" in dims else [])
                                           + ([province or "Todas"] if "province" in dims else []))
                            tasks.append(("r:" + family, key,
                                          context(first, month_end(meses[j]), channel, province)))
        results = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            for group, key, rows in pool.map(run, tasks):
                results.setdefault(group, {})[key] = rows
        _, snapshot_id = snapshot(dw)
        data = {
            "meta": {
                "snapshot_id": snapshot_id,
                "desde": HISTORICAL_START.isoformat(),
                "hasta": HISTORICAL_END.isoformat(),
                "top_n": TOP_N,
                "alcance": FILTER_SCOPE,
            },
            "meses": [m.isoformat() for m in meses],
            "canales": dimension("channel", "code", "name"),
            "provincias": dimension("province", "code", "name"),
            "productos": dimension("product", "product_id", "name"),
            "mensual": {family: pack(results["m:" + family], levels, drop={"level"})
                        for family, levels in MONTHLY_LEVELS.items()},
            "rangos": {family: pack(results["r:" + family], levels, drop={"month_start"}
                                    | ({"level"} if levels == {"total"} else set()))
                       for family, levels in RANGE_LEVELS.items()},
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
