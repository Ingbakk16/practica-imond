#!/usr/bin/env python3
"""Prepara KPIs BigQuery; solo consulta la nube con --execute."""
from contextlib import redirect_stdout
from dataclasses import asdict
from datetime import date
import argparse
import json
from pathlib import Path
import re
import sys

from config import Config
from ranking_mensual import query_parameters, ranking_queries

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from calculate_metrics import CONTRACT_VERSION, Context, FAMILIES


def metric_queries(project):
    ranking = ranking_queries(project)
    return {
        "validate_filters": ranking["validate_filters"],
        **{
            family: ranking["ranking"] if family == "ranking" else (
                ROOT / "metrics" / f"{family}_bigquery.sql"
            ).read_text(encoding="utf-8").format(project=project)
            for family in FAMILIES
        },
    }


def parameters_for_sql(context, sql):
    names = set(re.findall(r"@([a-z_]+)", sql))
    return [parameter for parameter in query_parameters(context) if parameter.name in names]


def query_metrics(config, context):
    queries = metric_queries(config.project)
    client = config.client()
    invalid = list(config.query(client, queries["validate_filters"],
                                parameters_for_sql(context, queries["validate_filters"])))
    if invalid:
        values = [(row["filter_name"], row["value"]) for row in invalid]
        raise ValueError(f"Filtros desconocidos: {values}")
    return {
        family: [dict(row) for row in config.query(
            client, queries[family], parameters_for_sql(context, queries[family])
        )]
        for family in FAMILIES
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 9, 30))
    parser.add_argument("--channel", action="append", default=[])
    parser.add_argument("--province", action="append", default=[])
    parser.add_argument("--product", action="append", type=int, default=[])
    parser.add_argument("--top-n", type=int, default=5)
    parser.add_argument("--execute", action="store_true",
                        help="Ejecutar seis consultas de solo lectura; requiere ADC y puede tener costo.")
    args = parser.parse_args(argv)
    try:
        config = Config.from_env()
        context = Context(args.start, args.end, tuple(args.channel), tuple(args.province),
                          tuple(args.product), args.top_n)
        queries = metric_queries(config.project)
        report = {
            "contract_version": CONTRACT_VERSION, "context_id": context.context_id,
            "context": asdict(context), "source": f"{config.project}.ecobottle_analytics",
            "mode": "executed" if args.execute else "prepared",
            "location": config.location, "maximum_bytes_billed": config.maximum_bytes_billed,
        }
        if args.execute:
            with redirect_stdout(sys.stderr):
                report["metrics"] = query_metrics(config, context)
        else:
            report["queries"] = {
                name: {
                    "sql": sql,
                    "query_parameters": [p.to_api_repr() for p in parameters_for_sql(context, sql)],
                }
                for name, sql in queries.items()
            }
        print(json.dumps(report, default=str, ensure_ascii=False, indent=2))
    except ValueError as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
