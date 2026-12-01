#!/usr/bin/env python3
"""Read-only acceptance checks for the kpi_* tables that Power BI imports.

Run after the dbt build and reconciliations. A failed check exits nonzero and
leaves every table untouched. --expected-date checks the scheduled business-day
watermark of validated daily batches.
"""

import argparse
from datetime import date
import json
from pathlib import Path

from google.cloud import bigquery

from config import Config

HISTORICAL = "43d77e5c79ab8ccd"
YEAR_2024 = "c5a765e075b7ac60"
HISTORICAL_ONLINE = "5412d21e40c3c311"
HISTORICAL_OFFLINE = "857c08979e1971f9"

ROW_COUNTS = {
    "kpi_contexts": 45,
    "kpi_sales": 747,
    "kpi_sessions": 675,
    "kpi_nps": 675,
    "kpi_products": 2025,
    "kpi_ranking": 1260,
}

# Historical references reconciled against raw/ and dw/ (METRICAS.md).
REFERENCES = {
    "historical_sales": ("kpi_sales", HISTORICAL, "level = 'total'", {
        "ventas_ars": "382410636.00", "pedidos": "10998", "clientes_compradores": "3194",
        "ROUND(ticket_promedio_ars, 2)": "34770.93",
    }),
    "january_2024_sales": ("kpi_sales", YEAR_2024,
                           "level = 'month' AND month_start = DATE '2024-01-01'", {
        "ventas_ars": "15965464.50", "pedidos": "460", "clientes_compradores": "431",
    }),
    "historical_products": ("kpi_products", HISTORICAL, "level = 'total'", {
        "ventas_producto_ars": "309891600.00", "unidades_vendidas": "23545",
    }),
    "historical_sessions": ("kpi_sessions", HISTORICAL, "level = 'total'", {
        "sesiones": "100363", "sesiones_anonimas": "70751",
        "usuarios_identificados_activos": "3077", "usuarios_activos": "73828",
    }),
    "historical_nps": ("kpi_nps", HISTORICAL, "level = 'total'", {
        "respuestas": "3083", "promotores": "1428", "detractores": "503", "ROUND(nps, 1)": "30.0",
    }),
    "online_nps": ("kpi_nps", HISTORICAL_ONLINE, "level = 'total'", {"ROUND(nps, 1)": "24.0"}),
    "offline_nps": ("kpi_nps", HISTORICAL_OFFLINE, "level = 'total'", {"ROUND(nps, 1)": "40.9"}),
}


def acceptance_sql(project, expected_date=False):
    analytics = f"{project}.ecobottle_analytics"
    ops = f"{project}.ecobottle_ops"
    checks = []

    def check(name, condition):
        checks.append(f"SELECT '{name}' AS control FROM (SELECT 1) AS singleton WHERE {condition}")

    for table, rows in ROW_COUNTS.items():
        check(f"rows_{table}", f"(SELECT COUNT(*) FROM `{analytics}.{table}`) <> {rows}")

    for name, (table, context_id, where, expressions) in REFERENCES.items():
        source = f"`{analytics}.{table}` WHERE context_id = '{context_id}' AND {where}"
        conditions = [f"(SELECT COUNT(*) FROM {source}) <> 1"] + [
            f"(SELECT COUNTIF({expression} IS DISTINCT FROM {expected}) FROM {source}) <> 0"
            for expression, expected in expressions.items()
        ]
        check(name, " OR ".join(conditions))

    check("unvalidated_batches", f"""EXISTS (
        SELECT b.batch_id FROM `{ops}.daily_batches` AS b
        LEFT JOIN `{ops}.daily_validations` AS v
          ON b.batch_id = v.batch_id AND b.fingerprint = v.fingerprint
        GROUP BY b.batch_id
        HAVING COUNT(*) <> 1 OR COUNTIF(b.status = 'complete' AND v.validated_at IS NOT NULL) <> 1
    )""")
    if expected_date:
        check("expected_business_date", f"""
            (SELECT MAX(SAFE_CAST(batch_id AS DATE)) FROM `{ops}.daily_validations`)
                IS DISTINCT FROM @expected_date
        """)
    return "\nUNION ALL\n".join(checks)


def verify(config, expected_date=None, output=None):
    parameters = []
    if expected_date is not None:
        parameters.append(bigquery.ScalarQueryParameter("expected_date", "DATE", expected_date))
    rows = config.query(config.client(), acceptance_sql(config.project, expected_date is not None), parameters)
    failures = [row["control"] for row in rows]
    report = {"project": config.project, "expected_date": str(expected_date) if expected_date else None,
              "passed": not failures, "failed_controls": failures}
    if output:
        Path(output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if failures:
        raise ValueError("KPI acceptance failed: " + ", ".join(failures))
    print("KPI acceptance OK: row counts, historical references and validated batches.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-date", type=date.fromisoformat)
    parser.add_argument("--out", help="Write the acceptance result as JSON for the workflow artifact")
    args = parser.parse_args()
    verify(Config.from_env(), args.expected_date, args.out)
