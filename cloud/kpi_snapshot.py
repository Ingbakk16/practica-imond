#!/usr/bin/env python3
"""Before/after evidence for one daily batch, read-only.

  snapshot --dataset ecobottle_bi --out P0.json   totals of every published context
  expected --dir <batch dir> --out E.json         batch effect computed from its CSVs
  compare P0.json P1.json --expected E.json       acceptance of the batch effect
  compare P1.json P2.json                         a reprocess must change nothing

Contexts are matched by label, so the check does not depend on context ids.
"""

import argparse
import csv
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import sys

CHANNELS = {"1": "ONLINE", "2": "OFFLINE"}
PROVINCES = {"1": "BA", "2": "CBA", "3": "SF", "4": "MZA"}
GROWING = ("Histórico", "2026")
FIXED = ("2024", "2025", "Corte original")


def snapshot_sql(project, dataset):
    base = f"`{project}.{dataset}`"
    return f"""
SELECT c.label, c.periodo, c.canal, c.provincia, c.end_date, c.datos_hasta,
       s.pedidos, CAST(s.ventas_ars AS STRING) AS ventas_ars, s.ticket_promedio_ars,
       s.clientes_compradores, n.respuestas, n.nps, se.sesiones, se.usuarios_activos,
       p.datos_hasta AS publicado_hasta, p.publication_id
FROM {base}.kpi_contexts AS c
JOIN {base}.kpi_sales AS s ON s.context_id = c.context_id AND s.level = 'total'
JOIN {base}.kpi_nps AS n ON n.context_id = c.context_id AND n.level = 'total'
JOIN {base}.kpi_sessions AS se ON se.context_id = c.context_id AND se.level = 'total'
CROSS JOIN {base}.kpi_publication AS p
ORDER BY c.orden"""


def snapshot(config, dataset, output):
    rows = config.query(config.client(), snapshot_sql(config.project, dataset))
    data = [{key: (str(value) if hasattr(value, "isoformat") else value) for key, value in row.items()}
            for row in rows]
    Path(output).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(data)} contexts saved to {output}")


def read(path):
    with Path(path).open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def expected(directory, output):
    """Orders PAID/FULFILLED count as sales; province = shipping address (store for OFFLINE)."""
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    provinces = {row["address_id"]: PROVINCES[row["province_id"]] for row in read(directory / "address.csv")}
    provinces.update({store: PROVINCES[store] for store in PROVINCES})  # tiendas: address_id = store_id
    effect = Counter()
    for order in read(directory / "sales_order.csv"):
        if order["status"] not in ("PAID", "FULFILLED"):
            continue
        amount = Decimal(order["total_amount"])
        channel, province = CHANNELS[order["channel_id"]], provinces[order["shipping_address_id"]]
        for canal in ("Todos", channel):
            for provincia in ("Todas", province):
                effect[f"{canal}|{provincia}|pedidos"] += 1
                effect[f"{canal}|{provincia}|ventas_ars"] += amount
    sessions = len(read(directory / "web_session.csv"))
    data = {"date": manifest["date"], "sesiones": sessions,
            "effect": {key: str(value) for key, value in sorted(effect.items())}}
    Path(output).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Batch {manifest['date']}: {effect['Todos|Todas|pedidos']} sales, "
          f"ARS {effect['Todos|Todas|ventas_ars']}, {sessions} sessions")
    return data


def compare(before, after, batch=None):
    """Return failures; empty means accepted."""
    old = {row["label"]: row for row in before}
    new = {row["label"]: row for row in after}
    failures = []
    if set(old) != set(new):
        return [f"different contexts: {sorted(set(old) ^ set(new))}"]
    ignore = {"publication_id"}
    if batch is None:  # reprocess: identical numbers
        for label in old:
            if {k: v for k, v in old[label].items() if k not in ignore} != \
               {k: v for k, v in new[label].items() if k not in ignore}:
                failures.append(f"reprocess changed {label}")
        return failures
    effect = batch["effect"]
    for label, row in new.items():
        prior = old[label]
        if row["periodo"] in FIXED:
            if {k: v for k, v in prior.items() if k not in ignore | {"datos_hasta", "publicado_hasta"}} != \
               {k: v for k, v in row.items() if k not in ignore | {"datos_hasta", "publicado_hasta"}}:
                failures.append(f"{label}: fixed period changed")
            continue
        if row["periodo"] not in GROWING:
            continue
        key = f"{row['canal']}|{row['provincia']}"
        for metric in ("pedidos", "ventas_ars"):
            delta = Decimal(str(row[metric])) - Decimal(str(prior[metric]))
            if delta != Decimal(effect.get(f"{key}|{metric}", "0")):
                failures.append(f"{label}: Δ{metric} {delta} != {effect.get(f'{key}|{metric}', '0')}")
        if row["pedidos"]:
            ticket = float(Decimal(str(row["ventas_ars"])) / row["pedidos"])
            if abs(ticket - row["ticket_promedio_ars"]) > 1e-6:
                failures.append(f"{label}: ticket is not ventas/pedidos")
        if row["periodo"] == "Histórico" and row["respuestas"] != prior["respuestas"]:
            failures.append(f"{label}: NPS changed without survey data")
        if row["periodo"] == "2026" and (row["respuestas"] != 0 or row["nps"] is not None):
            failures.append(f"{label}: 2026 NPS must be empty, not zero")
        if row["canal"] == "Todos" and row["provincia"] == "Todas" and \
                row["sesiones"] - prior["sesiones"] != batch["sesiones"]:
            failures.append(f"{label}: Δsesiones != {batch['sesiones']}")
        if row["datos_hasta"] != batch["date"] or row["publicado_hasta"] != batch["date"]:
            failures.append(f"{label}: datos_hasta {row['datos_hasta']} != {batch['date']}")
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    take = commands.add_parser("snapshot")
    take.add_argument("--dataset", default="ecobottle_bi")
    take.add_argument("--out", required=True)
    effect = commands.add_parser("expected")
    effect.add_argument("--dir", required=True)
    effect.add_argument("--out", required=True)
    check = commands.add_parser("compare")
    check.add_argument("before")
    check.add_argument("after")
    check.add_argument("--expected")
    args = parser.parse_args()
    if args.command == "snapshot":
        from config import Config
        snapshot(Config.from_env(), args.dataset, args.out)
    elif args.command == "expected":
        expected(args.dir, args.out)
    else:
        load = lambda path: json.loads(Path(path).read_text(encoding="utf-8"))
        failures = compare(load(args.before), load(args.after), load(args.expected) if args.expected else None)
        for failure in failures:
            print("FAIL", failure)
        print("ACCEPTED" if not failures else f"{len(failures)} failures")
        sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
