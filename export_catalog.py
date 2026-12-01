#!/usr/bin/env python3
"""Exporta un catálogo de contextos precalculados para importar en BI.

Cada contexto se calcula desde los hechos del DW con el mismo contrato que
calculate_metrics.py. BI solo elige un contexto; nunca combina contextos.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path

import duckdb

from calculate_metrics import (
    CONTRACT_VERSION, FAMILIES, FILTER_SCOPE, HISTORICAL_END, ROOT, Context, calculate,
    context_hash, load_exports, prepare_output, snapshot, write_family,
)

ALLOWED_KEYS = {"label", "periodo", "start", "end", "channels", "provinces", "products", "top_n",
                "visible"}
OPEN_END = "latest"
LIST_SEPARATOR = "|"
SEED_PATH = ROOT / "dbt" / "seeds" / "kpi_context_catalog.csv"


@dataclass(frozen=True)
class CatalogEntry:
    """`context` está resuelto: su fin efectivo no supera la última fecha con datos."""
    order: int
    label: str
    periodo: str
    context: Context
    end_declared: date | None  # None: hasta la última fecha validada («latest»)
    visible: bool = True


def resolve(start, end_declared, data_until, **filters):
    """Devuelve el contexto con fin efectivo = mín(fin declarado, última fecha con datos).

    La identidad sale de la definición declarada, así que no cambia con cada lote.
    """
    if end_declared is not None:
        catalog_id = Context(start, end_declared, **filters).context_id
    else:
        catalog_id = context_hash({**Context(start, start, **filters).definition(),
                                   "end_date": OPEN_END})
    end = min(end_declared or data_until, data_until)
    end = max(end, start - timedelta(days=1))  # rango vacío si aún no hay datos del período
    return Context(start, end, **filters, catalog_id=catalog_id, allow_empty=True)


def load_catalog(path: Path, data_until: date = HISTORICAL_END):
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
        periodo = entry.get("periodo", label)
        if not isinstance(periodo, str) or not periodo.strip():
            raise ValueError(f"Contexto {label!r}: periodo inválido.")
        if label in labels:
            raise ValueError(f"Label repetido: {label!r}.")
        for key in ("channels", "provinces", "products"):
            if not isinstance(entry.get(key, []), list):
                raise ValueError(f"Contexto {label!r}: {key} debe ser una lista.")
        visible = entry.get("visible", True)
        if not isinstance(visible, bool):
            raise ValueError(f"Contexto {label!r}: visible debe ser true o false.")
        try:
            start = date.fromisoformat(entry["start"])
            end_declared = None if entry["end"] == OPEN_END else date.fromisoformat(entry["end"])
            filters = {
                "channels": tuple(entry.get("channels", [])),
                "provinces": tuple(entry.get("provinces", [])),
                "products": tuple(int(p) for p in entry.get("products", [])),
                "top_n": int(entry.get("top_n", 5)),
            }
            context = resolve(start, end_declared, data_until, **filters)
        except (KeyError, TypeError) as error:
            raise ValueError(f"Contexto {label!r}: start/end/top_n inválidos ({error}).") from error
        if context.context_id in ids:
            raise ValueError(f"{label!r} repite los parámetros de {ids[context.context_id]!r}.")
        labels.add(label)
        ids[context.context_id] = label
        catalog.append(CatalogEntry(position, label, periodo, context, end_declared, visible))
    return catalog


def context_row(entry: CatalogEntry):
    """Fila del selector: periodo/canal/provincia identifican un único contexto."""
    context = entry.context
    return {
        "context_id": context.context_id, "orden": entry.order, "label": entry.label,
        "periodo": entry.periodo,
        "canal": LIST_SEPARATOR.join(context.channels) or "Todos",
        "provincia": LIST_SEPARATOR.join(context.provinces) or "Todas",
        "start_date": context.start_date,
        "end_date": entry.end_declared or "",  # vacío: hasta la última fecha validada
        "channels": LIST_SEPARATOR.join(context.channels),
        "provinces": LIST_SEPARATOR.join(context.provinces),
        "products": LIST_SEPARATOR.join(str(p) for p in context.products),
        "top_n": context.top_n,
        "visible": str(entry.visible).lower(),
    }


def write_rows(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_seed(catalog, path: Path = SEED_PATH):
    """Genera el seed dbt; el JSON del catálogo es la única fuente editable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_rows(path, [context_row(entry) for entry in catalog])


def export_catalog(con, catalog, source_dir: Path, output: Path):
    output = prepare_output(source_dir, output)
    hashes, snapshot_id = snapshot(source_dir)
    computed = [(entry, calculate(con, entry.context)) for entry in catalog]
    output.mkdir(parents=True, exist_ok=True)
    write_rows(output / "contexts.csv",
               [{**context_row(entry), "snapshot_id": snapshot_id} for entry in catalog])
    for family in FAMILIES:
        write_family(output / f"{family}.csv", snapshot_id,
                     [(entry.context.context_id, results[family]) for entry, results in computed])
    manifest = {
        "contract_version": CONTRACT_VERSION, "snapshot_id": snapshot_id,
        "source": "warehouse_csv_snapshot", "source_files_sha256": hashes,
        "filter_scope": FILTER_SCOPE, "null_encoding": "empty CSV field",
        "list_separator": LIST_SEPARATOR, "empty_list_means": "todos",
        "contexts": [{"context_id": e.context.context_id, "label": e.label} for e in catalog],
    }
    (output / "catalog.json").write_text(
        json.dumps(manifest, default=str, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return snapshot_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dw", type=Path, default=ROOT / "dw")
    parser.add_argument("--catalog", type=Path, default=ROOT / "metrics" / "contextos.json")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="Carpeta nueva con los CSV calculados.")
    target.add_argument("--seed", nargs="?", const=SEED_PATH, type=Path,
                        help="Regenerar el seed dbt del catálogo (no lee el DW).")
    args = parser.parse_args()
    try:
        catalog = load_catalog(args.catalog)
        if args.seed:
            write_seed(catalog, args.seed)
            print(f"Seed con {len(catalog)} contextos escrito en {args.seed}")
            return
        with duckdb.connect(":memory:") as con:
            load_exports(con, args.dw)
            export_catalog(con, catalog, args.dw, args.out)
    except (ValueError, OSError, duckdb.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"{len(catalog)} contextos exportados a {args.out}")


if __name__ == "__main__":
    main()
