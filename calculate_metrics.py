#!/usr/bin/env python3
"""Calcula KPIs finales desde los CSV del DW, sin escribir en raw/ ni dw/."""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re

import duckdb

ROOT = Path(__file__).resolve().parent
CONTRACT_VERSION = 1
TABLES = (
    "dim_channel", "dim_province", "dim_product", "fact_sales_order",
    "fact_sales_order_item", "fact_web_session", "fact_nps_response",
)
FAMILIES = ("sales", "sessions", "nps", "products", "ranking")
# Corte del histórico original: los CSV de dw/ terminan acá; los lotes diarios
# posteriores solo existen en BigQuery.
HISTORICAL_START = date(2024, 1, 1)
HISTORICAL_END = date(2025, 9, 30)


def context_hash(definition):
    payload = json.dumps({"contract_version": CONTRACT_VERSION, **definition},
                         default=str, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Context:
    start_date: date
    end_date: date
    channels: tuple[str, ...] = ()
    provinces: tuple[str, ...] = ()
    products: tuple[int, ...] = ()
    top_n: int = 5
    # Identidad declarada en el catálogo (no cambia al avanzar la última fecha validada)
    # y rango vacío permitido cuando el fin efectivo queda antes del inicio.
    catalog_id: str | None = field(default=None, compare=False)
    allow_empty: bool = field(default=False, compare=False)

    def __post_init__(self):
        if self.start_date > self.end_date and not self.allow_empty:
            raise ValueError("La fecha inicial debe ser anterior o igual a la final.")
        if not 1 <= self.top_n <= 100:
            raise ValueError("top_n debe estar entre 1 y 100.")
        for name in ("channels", "provinces", "products"):
            object.__setattr__(self, name, tuple(sorted(set(getattr(self, name)))))

    def parameters(self):
        return {
            "start_date": self.start_date, "end_date": self.end_date,
            "channels": list(self.channels), "provinces": list(self.provinces),
            "products": list(self.products), "top_n": self.top_n,
        }

    def definition(self):
        values = asdict(self)
        del values["catalog_id"], values["allow_empty"]
        return values

    @property
    def context_id(self):
        return self.catalog_id or context_hash(self.definition())


def load_exports(con, directory: Path):
    for table in TABLES:
        path = directory / f"{table}.csv"
        if not path.is_file():
            raise ValueError(f"Falta {path}. Construir primero el warehouse.")
        types = {"venta_neta": "DECIMAL(18,2)"} if table in (
            "fact_sales_order", "fact_sales_order_item"
        ) else None
        con.read_csv(str(path), dtype=types).create_view(table)


def validate_filters(con, context: Context):
    for values, table, column in (
        (context.channels, "dim_channel", "code"),
        (context.provinces, "dim_province", "code"),
        (context.products, "dim_product", "product_id"),
    ):
        available = {row[0] for row in con.execute(f"select {column} from {table}").fetchall()}
        unknown = set(values) - available
        if unknown:
            raise ValueError(f"Filtro desconocido en {table}.{column}: {sorted(unknown)}")


def calculate(con, context: Context, coverage: bool = True):
    """KPIs del contexto. coverage=False omite la capa de cobertura mensual (columna
    `cobertura` y meses sin datos): es el contrato de las consultas ad hoc de
    cloud/metricas.py, que no filtran por días publicables."""
    validate_filters(con, context)
    results = {}
    for family in FAMILIES:
        sql = (ROOT / "metrics" / f"{family}.sql").read_text(encoding="utf-8")
        names = set(re.findall(r"\$([a-z_]+)", sql))
        parameters = {key: value for key, value in context.parameters().items() if key in names}
        cursor = con.execute(sql, parameters)
        columns = [column[0] for column in cursor.description]
        results[family] = [dict(zip(columns, row)) for row in cursor.fetchall()]
    if coverage:
        add_uncovered_months(con, context, results)
    else:
        for rows in results.values():
            for row in rows:
                row.pop("cobertura", None)
    return results


def uncovered_months(context: Context):
    """Meses del contexto sin ningún día del histórico (dw/ no tiene lotes diarios)."""
    month = context.start_date.replace(day=1)
    while month <= context.end_date:
        following = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        first = max(month, context.start_date)
        last = min(following - timedelta(days=1), context.end_date)
        if last < HISTORICAL_START or first > HISTORICAL_END:
            yield month
        month = following


def add_uncovered_months(con, context: Context, results):
    """Mismo contrato que dbt: los meses sin cobertura van con KPI NULL, nunca cero."""
    months = list(uncovered_months(context))
    if not months:
        return
    products = con.execute(
        "select product_id, name from dim_product"
        " where len($products) = 0 or list_contains($products, product_id) order by product_id",
        {"products": list(context.products)},
    ).fetchall()
    for family in ("sales", "sessions", "nps", "products"):
        columns = list(results[family][0])  # siempre hay una fila total
        blank = dict.fromkeys(columns)
        for month in months:
            results[family].append({**blank, "level": "month", "month_start": month,
                                    "cobertura": "sin datos"})
            if family == "products":
                results[family] += [
                    {**blank, "level": "month_product", "month_start": month,
                     "product_id": product_id, "producto": name, "cobertura": "sin datos"}
                    for product_id, name in products
                ]


FILTER_SCOPE = {
    "sales": ["date", "channel", "province"],
    "sessions": ["date"], "nps": ["date", "channel"],
    "products": ["date", "channel", "province", "product"],
    "ranking": ["date", "channel", "province"],
}
EMPTY_RANKING_COLUMNS = ["month_start", "product_id", "producto", "ventas_producto_ars",
                         "posicion", "destacado"]


def prepare_output(source_dir: Path, output: Path):
    """Valida que la salida sea nueva/vacía y no se solape con las fuentes."""
    source_dir, output = source_dir.resolve(), output.resolve()
    for protected in (ROOT / "raw", ROOT / "dw", source_dir):
        if output == protected or protected in output.parents or output in protected.parents:
            raise ValueError(f"La salida no puede solaparse con {protected}.")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("La salida debe ser una carpeta nueva o vacía; no se sobrescriben resultados.")
    return output


def snapshot(source_dir: Path):
    hashes = {
        f"{table}.csv": hashlib.sha256((source_dir / f"{table}.csv").read_bytes()).hexdigest()
        for table in TABLES
    }
    return hashes, hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def write_family(path: Path, snapshot_id, results_by_context):
    """Escribe una familia; cada fila conserva el contexto del que proviene."""
    columns = next((list(rows[0]) for _, rows in results_by_context if rows),
                   EMPTY_RANKING_COLUMNS)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["context_id", "snapshot_id", *columns])
        writer.writeheader()
        for context_id, rows in results_by_context:
            for row in rows:
                writer.writerow({"context_id": context_id, "snapshot_id": snapshot_id, **row})


def export_results(results, context: Context, source_dir: Path, output: Path):
    output = prepare_output(source_dir, output)
    hashes, snapshot_id = snapshot(source_dir)
    output.mkdir(parents=True, exist_ok=True)
    for family, rows in results.items():
        write_family(output / f"{family}.csv", snapshot_id, [(context.context_id, rows)])
    manifest = {
        "contract_version": CONTRACT_VERSION,
        "context_id": context.context_id, "snapshot_id": snapshot_id,
        "context": context.definition(), "source": "warehouse_csv_snapshot",
        "source_files_sha256": hashes,
        "filter_scope": FILTER_SCOPE,
        "null_encoding": "empty CSV field",
    }
    (output / "context.json").write_text(
        json.dumps(manifest, default=str, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dw", type=Path, default=ROOT / "dw")
    parser.add_argument("--start", type=date.fromisoformat, default=HISTORICAL_START)
    parser.add_argument("--end", type=date.fromisoformat, default=HISTORICAL_END)
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--province", action="append", default=[])
    parser.add_argument("--product", action="append", type=int, default=[])
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        context = Context(args.start, args.end, tuple(args.channel), tuple(args.province),
                          tuple(args.product), args.top_n)
        with duckdb.connect(":memory:") as con:
            load_exports(con, args.dw)
            results = calculate(con, context)
            export_results(results, context, args.dw, args.out)
    except (ValueError, OSError, duckdb.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Contexto {context.context_id} exportado a {args.out}")


if __name__ == "__main__":
    main()
