"""Read the existing DW contract; never invent a second warehouse schema."""

import re
from pathlib import Path


def warehouse_schema(root):
    tables = {}
    current = None
    for line in (root / "DICCIONARIO_DATOS.md").read_text(encoding="utf-8").splitlines():
        heading = re.fullmatch(r"### ((?:dim|fact)_\w+)", line)
        if heading:
            current = heading[1]
            tables[current] = []
        elif line.startswith("#"):
            current = None
        elif current and re.match(r"\| `\w+` \|", line):
            _, name, sql_type, _, description, *_ = line.split("|")
            sql_type = sql_type.strip().strip("`")
            kind = {
                "INTEGER": "int64", "BIGINT": "int64", "VARCHAR": "string",
                "DATE": "dateTime", "TIMESTAMP": "dateTime", "BOOLEAN": "boolean",
            }.get(sql_type)
            if sql_type.startswith("DECIMAL"):
                kind = "decimal"
            if kind is None:
                raise ValueError(f"Tipo DW no reconocido: {current}: {sql_type}")
            tables[current].append((
                name.strip().strip("`"), kind,
                description.strip().replace("`", ""),
            ))
    if len(tables) != 12 or sum(map(len, tables.values())) != 108:
        raise ValueError("Revisar el diccionario: se esperaban 12 tablas y 108 columnas.")
    return tables


def warehouse_relationships(tables):
    """Conformed dimensions, no fact-to-fact paths in the report model."""
    for table, fields in tables.items():
        if not table.startswith("fact_"):
            continue
        for name, _, _ in fields:
            if not name.endswith("_key"):
                continue
            dimension = "dim_date" if "date_key" in name else "dim_" + name.removesuffix("_key")
            key = "date_key" if dimension == "dim_date" else name
            if dimension not in tables:
                raise ValueError(f"Dimensión desconocida: {table}.{name}")
            yield table, name, dimension, key, name not in {
                "paid_date_key", "shipped_date_key", "delivered_date_key",
            }
