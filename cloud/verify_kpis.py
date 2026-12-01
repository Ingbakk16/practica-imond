#!/usr/bin/env python3
"""Read-only acceptance checks for the kpi_* tables that Power BI imports.

Run on ecobottle_analytics after rebuilding the KPI layer (gate before publishing),
and on ecobottle_bi after publishing. A failed check exits nonzero and changes
nothing. --expected-date checks the scheduled business-day watermark.

The original cut (2024-01-01..2025-09-30, «Corte original») and 2024 keep exact
historical references. «Histórico», 2025 and 2026 grow with validated daily batches,
so they are checked by invariants: their increment equals the validated batches.
"""

import argparse
from datetime import date
import json
from pathlib import Path

from google.cloud import bigquery

from config import Config

HISTORICAL = "43d77e5c79ab8ccd"  # «Corte original · Todos · Todas» (ex «Histórico»)
YEAR_2024 = "c5a765e075b7ac60"
HISTORICAL_ONLINE = "5412d21e40c3c311"
HISTORICAL_OFFLINE = "857c08979e1971f9"

CONTEXTS = 75
# Rows of the contexts that daily batches can never change (original cut and 2024).
FIXED_PERIODS = ("Corte original", "2024")
ROW_COUNTS = {
    "kpi_sales": 573,
    "kpi_sessions": 525,
    "kpi_nps": 525,
    "kpi_products": 1575,
    "kpi_ranking": 990,
}
# 2025 (ene–sep) del corte original: «2025» = esto + los lotes validados de 2025.
JAN_SEP_2025 = {"pedidos": 4906, "ventas_ars": "170630917.50"}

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


def acceptance_sql(project, expected_date=False, dataset="ecobottle_analytics"):
    analytics = f"{project}.{dataset}"
    ops = f"{project}.ecobottle_ops"
    checks = []

    def check(name, condition):
        checks.append(f"SELECT '{name}' AS control FROM (SELECT 1) AS singleton WHERE {condition}")

    contexts = f"`{analytics}.kpi_contexts`"
    fixed = ", ".join(f"'{period}'" for period in FIXED_PERIODS)
    check("rows_kpi_contexts", f"(SELECT COUNT(*) FROM {contexts}) <> {CONTEXTS}")
    for table, rows in ROW_COUNTS.items():
        check(f"rows_{table}", f"""(SELECT COUNT(*) FROM `{analytics}.{table}` AS t
            JOIN {contexts} AS c ON c.context_id = t.context_id
            WHERE c.periodo IN ({fixed})) <> {rows}""")

    for name, (table, context_id, where, expressions) in REFERENCES.items():
        source = f"`{analytics}.{table}` WHERE context_id = '{context_id}' AND {where}"
        conditions = [f"(SELECT COUNT(*) FROM {source}) <> 1"] + [
            f"(SELECT COUNTIF({expression} IS DISTINCT FROM {expected}) FROM {source}) <> 0"
            for expression, expected in expressions.items()
        ]
        check(name, " OR ".join(conditions))

    # Growing periods: increments equal the validated batches, nothing more.
    days = f"`{analytics}.kpi_covered_days`"
    orders = f"`{analytics}.fact_sales_order`"
    def growing(period):
        return (f"(SELECT s.{{m}} FROM `{analytics}.kpi_sales` AS s JOIN {contexts} AS c"
                f" ON c.context_id = s.context_id WHERE s.level = 'total' AND c.periodo = '{period}'"
                f" AND c.canal = 'Todos' AND c.provincia = 'Todas')")
    def batches(year=None):
        where = f" AND EXTRACT(YEAR FROM d.date_value) = {year}" if year else ""
        return (f"(SELECT {{agg}} FROM {orders} AS o JOIN {days} AS d ON d.date_value = DATE(o.order_date)"
                f" WHERE o.es_venta AND d.origen = 'lote'{where})")
    base = f"`{analytics}.kpi_sales` WHERE context_id = '{HISTORICAL}' AND level = 'total'"
    for name, period, reference, year in (
        ("historico_equals_original_plus_batches", "Histórico", "base", None),
        ("year_2025_equals_jan_sep_plus_batches", "2025", "jan_sep", 2025),
        ("year_2026_equals_its_batches", "2026", None, 2026),
    ):
        conditions = []
        for metric, agg, original in (("pedidos", "COUNT(*)", JAN_SEP_2025["pedidos"]),
                                      ("ventas_ars", "COALESCE(SUM(o.venta_neta), 0)",
                                       JAN_SEP_2025["ventas_ars"])):
            start = {"base": f"(SELECT {metric} FROM {base})", "jan_sep": str(original), None: "0"}[reference]
            conditions.append(f"{growing(period).format(m=metric)} IS DISTINCT FROM"
                              f" {start} + {batches(year).format(agg=agg)}")
        check(name, " OR ".join(conditions))
    nps = (f"(SELECT n.respuestas FROM `{analytics}.kpi_nps` AS n JOIN {contexts} AS c"
           " ON c.context_id = n.context_id WHERE n.level = 'total' AND c.periodo = '{p}'"
           " AND c.canal = 'Todos' AND c.provincia = 'Todas')")
    check("daily_batches_add_no_nps", f"{nps.format(p='Histórico')} IS DISTINCT FROM {nps.format(p='Corte original')}")
    publication = f"`{analytics}.kpi_publication`"
    check("publication_consistency", f"""(SELECT COUNT(*) FROM {publication}) <> 1
        OR EXISTS (SELECT 1 FROM {contexts} WHERE datos_hasta IS DISTINCT FROM
                   (SELECT datos_hasta FROM {publication}))
        OR (SELECT datos_hasta FROM {publication}) IS DISTINCT FROM (SELECT MAX(date_value) FROM {days})
        OR EXISTS (SELECT 1 FROM {contexts} WHERE end_date > datos_hasta AND end_date >= start_date)""")

    check("unvalidated_batches", f"""EXISTS (
        SELECT b.batch_id FROM `{ops}.daily_batches` AS b
        LEFT JOIN `{ops}.daily_validations` AS v
          ON b.batch_id = v.batch_id AND b.fingerprint = v.fingerprint
        GROUP BY b.batch_id
        HAVING COUNT(*) <> 1 OR COUNTIF(b.status = 'complete' AND v.validated_at IS NOT NULL) <> 1
    )""")
    if expected_date:
        check("expected_business_date", f"""
            (SELECT datos_hasta FROM {publication}) IS DISTINCT FROM @expected_date
        """)
    return "\nUNION ALL\n".join(checks)


def verify(config, expected_date=None, output=None, dataset="ecobottle_analytics"):
    parameters = []
    if expected_date is not None:
        parameters.append(bigquery.ScalarQueryParameter("expected_date", "DATE", expected_date))
    rows = config.query(config.client(),
                        acceptance_sql(config.project, expected_date is not None, dataset), parameters)
    failures = [row["control"] for row in rows]
    report = {"project": config.project, "dataset": dataset,
              "expected_date": str(expected_date) if expected_date else None,
              "passed": not failures, "failed_controls": failures}
    if output:
        Path(output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if failures:
        raise ValueError("KPI acceptance failed: " + ", ".join(failures))
    print(f"KPI acceptance OK on {dataset}: original cut, batch increments and coverage.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-date", type=date.fromisoformat)
    parser.add_argument("--out", help="Write the acceptance result as JSON for the workflow artifact")
    parser.add_argument("--dataset", default="ecobottle_analytics",
                        choices=("ecobottle_analytics", "ecobottle_bi"))
    args = parser.parse_args()
    verify(Config.from_env(), args.expected_date, args.out, args.dataset)
