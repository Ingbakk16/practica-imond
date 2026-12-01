"""Precompute short, factual commercial narratives outside Power BI."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import duckdb

from calculate_metrics import HISTORICAL_END, ROOT, calculate, load_exports, snapshot
from export_catalog import load_catalog


OUTPUT = ROOT / "powerbi/storytelling.json"
MONTHS = ("", "ene", "feb", "mar", "abr", "may", "jun",
          "jul", "ago", "sep", "oct", "nov", "dic")
PROVINCES = {"BA": "Buenos Aires", "CBA": "Córdoba", "SF": "Santa Fe", "MZA": "Mendoza"}
def number(value, precision=1):
    return f"{value:,.{precision}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def month(value):
    return f"{MONTHS[value.month]} {value.year}"


def millions(value):
    return "ARS " + number(float(value) / 1_000_000) + " M"


def notes_for(families):
    sales = families["sales"]
    months = sorted((r for r in sales if r["level"] == "month"), key=lambda r: r["month_start"])
    provinces = [r for r in sales if r["level"] == "province"]
    sessions = [r for r in families["sessions"] if r["level"] == "month"]
    nps_total = next(r for r in families["nps"] if r["level"] == "total")
    nps_months = sorted(
        (r for r in families["nps"] if r["level"] == "month"),
        key=lambda r: r["month_start"],
    )
    notes = {}
    if months:
        peak = max(months, key=lambda r: r["ventas_ars"])
        notes["panorama"] = f"El máximo de ventas fue en {month(peak['month_start'])}: {millions(peak['ventas_ars'])}."
        if sessions:
            web_peak = max(sessions, key=lambda r: r["usuarios_activos"])
            if web_peak["month_start"] == peak["month_start"]:
                notes["panorama"] += " El pico de actividad web coincide en ese mes."
            else:
                notes["panorama"] += f" El pico de actividad web fue en {month(web_peak['month_start'])}."
        last = months[-1]
        if len(months) > 1 and months[-2]["ventas_ars"]:
            previous = months[-2]
            change = 100 * (float(last["ventas_ars"]) / float(previous["ventas_ars"]) - 1)
            notes["mercados_cierre"] = (
                f"{month(last['month_start']).capitalize()} cerró "
                f"{'+' if change >= 0 else ''}{number(change)}% frente a {month(previous['month_start'])}. "
                f"Su ticket fue ARS {number(last['ticket_promedio_ars'], 0)}."
            )
        else:
            notes["mercados_cierre"] = (
                f"El último mes con ventas fue {month(last['month_start'])}: {millions(last['ventas_ars'])}. "
                "No hay un mes previo comparable."
            )
    else:
        notes["panorama"] = "No se registran ventas en esta selección."
        notes["mercados_cierre"] = "No hay meses con ventas para evaluar el cierre comercial."
    if provinces:
        lead = max(provinces, key=lambda r: r["ventas_ars"])
        total = sum(float(r["ventas_ars"]) for r in provinces)
        label = PROVINCES.get(lead["province"], lead["province"])
        if len(provinces) > 1 and total:
            notes["mercados_foco"] = (
                f"{label} concentra el {number(100 * float(lead['ventas_ars']) / total)}% de las ventas: "
                f"{millions(lead['ventas_ars'])}. Es el principal mercado por facturación."
            )
        else:
            notes["mercados_foco"] = f"{label} registra {millions(lead['ventas_ars'])} y {number(lead['pedidos'], 0)} pedidos vendidos."
    else:
        notes["mercados_foco"] = "No hay ventas provinciales para esta selección."
    winners = [r for r in families["ranking"] if r["posicion"] == 1]
    if winners:
        counts = Counter(r["producto"] for r in winners)
        leader = max(sorted(counts), key=counts.get)
        last = max(winners, key=lambda r: r["month_start"])
        notes["productos"] = (
            f"{leader} lidera {counts[leader]} de {len(winners)} meses con ventas. "
            f"En {month(last['month_start'])} ganó {last['producto']}: {millions(last['ventas_producto_ars'])}."
        )
    else:
        notes["productos"] = "No hay productos con ventas para construir un ranking."
    responses = nps_total["respuestas"]
    if responses:
        notes["nps_perfil"] = (
            f"Promotores: {number(100 * nps_total['promotores'] / responses)}%; "
            f"detractores: {number(100 * nps_total['detractores'] / responses)}%. "
            f"El saldo es {number(nps_total['nps'])} puntos, sobre {number(responses, 0)} respuestas."
        )
    else:
        notes["nps_perfil"] = "No hay respuestas en esta selección; el NPS no se interpreta como cero."
    if len(nps_months) > 1:
        first, last = nps_months[0], nps_months[-1]
        change = last["nps"] - first["nps"]
        notes["nps_cambio"] = (
            f"De {month(first['month_start'])} a {month(last['month_start'])}, el NPS pasó de "
            f"{number(first['nps'])} a {number(last['nps'])} "
            f"({'+' if change >= 0 else ''}{number(change)} puntos). "
            f"El último mes reúne {number(last['respuestas'], 0)} respuestas."
        )
    elif nps_months:
        notes["nps_cambio"] = "Solo hay un mes con respuestas: no se presenta una tendencia entre meses."
    else:
        notes["nps_cambio"] = "No hay meses con respuestas para evaluar la evolución de satisfacción."
    return notes


def build():
    catalog = load_catalog(ROOT / "metrics/contextos.json")
    _, source_snapshot_id = snapshot(ROOT / "dw")
    rows = []
    with duckdb.connect(":memory:") as con:
        load_exports(con, ROOT / "dw")
        # Solo contextos que los lotes diarios no pueden cambiar (los relatos salen de dw/):
        # Corte original y 2024. Histórico, 2025 y 2026 crecen en BigQuery y no tienen relato.
        for entry in catalog:
            if entry.end_declared is None or entry.end_declared > HISTORICAL_END:
                continue
            rows.append({
                "context_id": entry.context.context_id,
                **notes_for(calculate(con, entry.context)),
            })
    return {"source_snapshot_id": source_snapshot_id, "contexts": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    content = json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != content:
            raise SystemExit("Regenerar storytelling.json con powerbi/build_storytelling.py")
    else:
        OUTPUT.write_text(content, encoding="utf-8")
    count = len(json.loads(content)["contexts"])
    print(f"{count} contextos de relatos comerciales " + ("verificados." if args.check else "precalculados."))


if __name__ == "__main__":
    main()
