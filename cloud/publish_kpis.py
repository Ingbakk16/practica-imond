#!/usr/bin/env python3
"""Publish the validated KPI build to ecobottle_bi in one BigQuery transaction.

Power BI imports only ecobottle_bi. Run after dbt rebuilt the KPI layer with the
validated batches, and after verify_kpis.py accepted it. Either every KPI table and
the publication row change together, or nothing changes: a failed or reprocessed
batch can never leave a mixed state behind. This command does not create datasets
or change IAM; ecobottle_bi must exist in the configured location.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import uuid

from google.cloud import bigquery

from config import Config

TARGET = "ecobottle_bi"
SOURCE = "ecobottle_analytics"
KPI_TABLES = ("kpi_contexts", "kpi_sales", "kpi_sessions", "kpi_nps", "kpi_products",
              "kpi_ranking", "kpi_covered_days")
PUBLICATION = "kpi_publication"
PUBLICATION_FIELDS = [
    bigquery.SchemaField("publication_id", "STRING"),
    bigquery.SchemaField("published_at", "TIMESTAMP"),
    bigquery.SchemaField("etiqueta", "STRING"),
    bigquery.SchemaField("etiqueta_nps", "STRING"),
]
REQUIRED_NODES = {f"model.ecobottle.{name}" for name in (*KPI_TABLES, PUBLICATION, "kpi_months")} | {
    "test.ecobottle.kpi_contracts", "test.ecobottle.kpi_batch_increment",
}
# Dimensions and facts reach Power BI as views: facts only on published days, the
# calendar only up to the published date. They read ecobottle_analytics live, but
# rows of published days never change, so they stay consistent with the KPI tables.
FACT_DATE_KEYS = {
    "fact_sales_order": "date_key", "fact_sales_order_item": "date_key",
    "fact_web_session": "date_key", "fact_nps_response": "date_key",
    "fact_payment": "order_date_key", "fact_shipment": "order_date_key",
}
DIMENSIONS = ("dim_channel", "dim_customer", "dim_product", "dim_province", "dim_store")


def check_build(path, now=None):
    """Fail closed on missing/stale/failed dbt artifacts, before any cloud write."""
    artifact = json.loads(Path(path).read_text())
    generated = datetime.fromisoformat(artifact["metadata"]["generated_at"].replace("Z", "+00:00"))
    now = now or datetime.now(timezone.utc)
    if generated.tzinfo is None or not timedelta(0) <= now - generated <= timedelta(hours=2):
        raise ValueError("dbt run_results must be from the successful build in the last two hours")
    results = artifact["results"]
    if not results or any(result["status"] not in ("success", "pass") for result in results):
        raise ValueError("dbt build contains failures, warnings, or skipped nodes")
    passed = {result["unique_id"] for result in results}
    if not REQUIRED_NODES <= passed:
        missing = ", ".join(sorted(REQUIRED_NODES - passed))
        raise ValueError(f"Rebuild the KPI layer and its contracts before publishing: {missing}")


def view_sql(project):
    source, target = f"{project}.{SOURCE}", f"{project}.{TARGET}"
    days = f"`{target}.kpi_covered_days`"
    views = {name: f"SELECT * FROM `{source}.{name}`" for name in DIMENSIONS}
    views["dim_date"] = (f"SELECT * FROM `{source}.dim_date` WHERE date_value BETWEEN DATE '2024-01-01'"
                         f" AND (SELECT MAX(date_value) FROM {days})")
    for name, key in FACT_DATE_KEYS.items():
        views[name] = (f"SELECT f.* FROM `{source}.{name}` AS f WHERE f.{key} IN"
                       f" (SELECT CAST(FORMAT_DATE('%Y%m%d', date_value) AS INT64) FROM {days})")
    return {name: f"CREATE OR REPLACE VIEW `{target}.{name}` AS {sql}" for name, sql in views.items()}


def publication_sql(project):
    source, target = f"{project}.{SOURCE}", f"{project}.{TARGET}"
    ops = f"{project}.ecobottle_ops"
    statements = [f"""
BEGIN TRANSACTION;
ASSERT (SELECT COUNT(*) FROM `{source}.{PUBLICATION}`) = 1
    AS 'The KPI build must have exactly one publication row';
ASSERT (SELECT datos_hasta FROM `{source}.{PUBLICATION}`) = (
    SELECT GREATEST(DATE '2025-09-30', COALESCE(MAX(CAST(b.batch_id AS DATE)), DATE '2025-09-30'))
    FROM `{ops}.daily_batches` AS b
    JOIN `{ops}.daily_validations` AS v ON v.batch_id = b.batch_id AND v.fingerprint = b.fingerprint
    WHERE b.status = 'complete'
) AS 'Rebuild the KPI layer after marking batches as validated';
"""]
    for name in KPI_TABLES:
        statements.append(f"""
DELETE FROM `{target}.{name}` WHERE TRUE;
INSERT INTO `{target}.{name}` SELECT * FROM `{source}.{name}`;
""")
    statements.append(f"""
DELETE FROM `{target}.{PUBLICATION}` WHERE TRUE;
INSERT INTO `{target}.{PUBLICATION}`
SELECT p.*, @publication_id, CURRENT_TIMESTAMP(),
       FORMAT('Datos validados hasta %s · publicados %s', FORMAT_DATE('%d/%m/%Y', p.datos_hasta),
              FORMAT_TIMESTAMP('%d/%m/%Y %H:%M', CURRENT_TIMESTAMP(), 'America/Argentina/Buenos_Aires')),
       FORMAT('Encuestas NPS hasta %s · los lotes diarios no incluyen NPS',
              FORMAT_DATE('%d/%m/%Y', p.datos_nps_hasta))
FROM `{source}.{PUBLICATION}` AS p;
COMMIT TRANSACTION;
""")
    return "\n".join(statements)


def schema_signature(schema):
    return [(field.name, field.field_type, field.mode) for field in schema]


def publish(config, run_results):
    check_build(run_results)
    client = config.client()
    for dataset in (SOURCE, TARGET, "ecobottle_ops"):
        if client.get_dataset(f"{config.project}.{dataset}").location.upper() != config.location.upper():
            raise ValueError(f"Dataset {dataset} must be in {config.location}")
    schemas = {name: client.get_table(f"{config.project}.{SOURCE}.{name}").schema for name in KPI_TABLES}
    schemas[PUBLICATION] = [*client.get_table(f"{config.project}.{SOURCE}.{PUBLICATION}").schema,
                            *PUBLICATION_FIELDS]
    existing = {table.table_id: table for table in client.list_tables(f"{config.project}.{TARGET}")}
    for name, schema in schemas.items():
        if name in existing:
            table = client.get_table(f"{config.project}.{TARGET}.{name}")
            if table.table_type != "TABLE" or schema_signature(table.schema) != schema_signature(schema):
                raise ValueError(f"Published schema changed for {name}; migrate it explicitly. "
                                 "No data was replaced")
    for name, schema in schemas.items():
        if name not in existing:
            client.create_table(bigquery.Table(f"{config.project}.{TARGET}.{name}", schema=schema))
    publication_id = str(uuid.uuid4())
    config.query(client, publication_sql(config.project), [
        bigquery.ScalarQueryParameter("publication_id", "STRING", publication_id),
    ])
    for sql in view_sql(config.project).values():
        config.query(client, sql)
    print(f"KPI publication {publication_id} committed to {config.project}.{TARGET}")
    return publication_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-results", default="dbt/target/run_results.json")
    args = parser.parse_args()
    publish(Config.from_env(), args.run_results)
