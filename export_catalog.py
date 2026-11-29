#!/usr/bin/env python3
"""Exporta un catálogo de contextos precalculados para importar en BI.

Cada contexto se calcula desde los hechos del DW con el mismo contrato que
calculate_metrics.py. BI solo elige un contexto; nunca combina contextos.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
import json
from pathlib import Path

import duckdb

from calculate_metrics import (
    CONTRACT_VERSION, FAMILIES, FILTER_SCOPE, ROOT, Context, calculate, load_exports,
    prepare_output, snapshot, write_family,
)

ALLOWED_KEYS = {"label", "start", "end", "channels", "provinces", "products", "top_n"}
LIST_SEPARATOR = "|"


def load_catalog(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Catálogo inválido {path}: {error}") from error
    if data.get("contract_version") != CONTRACT_VERSION:
        raise ValueError(f"El catálogo debe declarar contract_version {CONTRACT_VERSION}.")
    entries = data.get("contexts")
    if not isinstance(entries, list) or not entries:
        raise ValueError("El catálogo debe contener al menos un contexto.")
    catalog, labels, ids = [], set(), {}
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ValueError(f"Contexto {position}: debe ser un objeto.")
        unknown = set(entry) - ALLOWED_KEYS
        if unknown:
            raise ValueError(f"Contexto {position}: claves desconocidas {sorted(unknown)}.")
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"Contexto {position}: falta label.")
        if label in labels:
            raise ValueError(f"Label repetido: {label!r}.")
        for key in ("channels", "provinces", "products"):
            if not isinstance(entry.get(key, []), list):
                raise ValueError(f"Contexto {label!r}: {key} debe ser una lista.")
        try:
            context = Context(
                date.fromisoformat(entry["start"]), date.fromisoformat(entry["end"]),
                tuple(entry.get("channels", [])), tuple(entry.get("provinces", [])),
                tuple(int(p) for p in entry.get("products", [])), int(entry.get("top_n", 5)),
            )
        except (KeyError, TypeError) as error:
            raise ValueError(f"Contexto {label!r}: start/end/top_n inválidos ({error}).") from error
        if context.context_id in ids:
            raise ValueError(f"{label!r} repite los parámetros de {ids[context.context_id]!r}.")
        labels.add(label)
        ids[context.context_id] = label
        catalog.append((position, label, context))
    return catalog


def context_row(order, label, context, snapshot_id):
    return {
        "context_id": context.context_id, "snapshot_id": snapshot_id,
        "orden": order, "label": label,
        "start_date": context.start_date, "end_date": context.end_date,
        "channels": LIST_SEPARATOR.join(context.channels),
        "provinces": LIST_SEPARATOR.join(context.provinces),
        "products": LIST_SEPARATOR.join(str(p) for p in context.products),
        "top_n": context.top_n,
    }


def export_catalog(con, catalog, source_dir: Path, output: Path):
    output = prepare_output(source_dir, output)
    hashes, snapshot_id = snapshot(source_dir)
    computed = [(label, context, calculate(con, context)) for _, label, context in catalog]
    output.mkdir(parents=True, exist_ok=True)
    rows = [context_row(order, label, context, snapshot_id) for order, label, context in catalog]
    with (output / "contexts.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for family in FAMILIES:
        write_family(output / f"{family}.csv", snapshot_id,
                     [(context.context_id, results[family]) for _, context, results in computed])
    manifest = {
        "contract_version": CONTRACT_VERSION, "snapshot_id": snapshot_id,
        "source": "warehouse_csv_snapshot", "source_files_sha256": hashes,
        "filter_scope": FILTER_SCOPE, "null_encoding": "empty CSV field",
        "list_separator": LIST_SEPARATOR, "empty_list_means": "todos",
        "contexts": [{"context_id": c.context_id, "label": label} for _, label, c in catalog],
    }
    (output / "catalog.json").write_text(
        json.dumps(manifest, default=str, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return snapshot_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dw", type=Path, default=ROOT / "dw")
    parser.add_argument("--catalog", type=Path, default=ROOT / "metrics" / "contextos.json")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        catalog = load_catalog(args.catalog)
        with duckdb.connect(":memory:") as con:
            load_exports(con, args.dw)
            export_catalog(con, catalog, args.dw, args.out)
    except (ValueError, OSError, duckdb.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"{len(catalog)} contextos exportados a {args.out}")


if __name__ == "__main__":
    main()
