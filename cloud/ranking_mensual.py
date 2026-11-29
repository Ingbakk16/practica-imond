#!/usr/bin/env python3
"""Prepara el ranking BigQuery; solo consulta la nube con --execute."""
from contextlib import redirect_stdout
from dataclasses import asdict
from datetime import date
import argparse
import json
from pathlib import Path
import re
import sys

from google.cloud import bigquery

from config import Config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from calculate_metrics import CONTRACT_VERSION, Context


def ranking_queries(project):
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,61}[a-z0-9]", project):
        raise ValueError("ID de proyecto inválido.")
    return {
        name: (ROOT / "metrics" / filename).read_text(encoding="utf-8").format(project=project)
        for name, filename in (
            ("validate_filters", "ranking_filters_bigquery.sql"),
            ("ranking", "ranking_bigquery.sql"),
        )
    }


def query_parameters(context, filters_only=False):
    arrays = [
        bigquery.ArrayQueryParameter("channels", "STRING", list(context.channels)),
        bigquery.ArrayQueryParameter("provinces", "STRING", list(context.provinces)),
        bigquery.ArrayQueryParameter("products", "INT64", list(context.products)),
    ]
    if filters_only:
        return arrays
    return [
        bigquery.ScalarQueryParameter("start_date", "DATE", context.start_date),
        bigquery.ScalarQueryParameter("end_date", "DATE", context.end_date),
        *arrays,
        bigquery.ScalarQueryParameter("top_n", "INT64", context.top_n),
    ]


def query_ranking(config, context):
    queries = ranking_queries(config.project)
    client = config.client()
    invalid = list(config.query(client, queries["validate_filters"],
                                query_parameters(context, filters_only=True)))
    if invalid:
        values = [(row["filter_name"], row["value"]) for row in invalid]
        raise ValueError(f"Filtros desconocidos: {values}")
    return [dict(row) for row in config.query(client, queries["ranking"], query_parameters(context))]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 9, 30))
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--province", action="append", default=[])
    parser.add_argument("--product", action="append", type=int, default=[])
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--execute", action="store_true",
                        help="Ejecutar dos consultas de solo lectura; requiere ADC y puede tener costo.")
    args = parser.parse_args(argv)
    try:
        config = Config.from_env()
        context = Context(args.start, args.end, tuple(args.channel), tuple(args.province),
                          tuple(args.product), args.top_n)
        queries = ranking_queries(config.project)
        report = {
            "contract_version": CONTRACT_VERSION, "context_id": context.context_id,
            "context": asdict(context), "source": f"{config.project}.ecobottle_analytics",
            "mode": "executed" if args.execute else "prepared",
            "location": config.location, "maximum_bytes_billed": config.maximum_bytes_billed,
        }
        if args.execute:
            with redirect_stdout(sys.stderr):
                report["ranking"] = query_ranking(config, context)
        else:
            report["queries"] = queries
            report["query_parameters"] = [p.to_api_repr() for p in query_parameters(context)]
        print(json.dumps(report, default=str, ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
