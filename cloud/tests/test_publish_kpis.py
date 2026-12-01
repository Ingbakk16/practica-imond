"""Atomic KPI publication: guards in Python and the transaction itself in DuckDB."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import duckdb
from google.cloud import bigquery
from sqlglot import transpile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "cloud"))
sys.path.insert(0, str(ROOT / "cloud" / "tests"))
sys.path.insert(0, str(ROOT))
from calculate_metrics import load_exports
from export_catalog import SEED_PATH
from publish_kpis import (DIMENSIONS, FACT_DATE_KEYS, KPI_TABLES, PUBLICATION, REQUIRED_NODES,
                          check_build, publication_sql, publish, view_sql)
from test_kpi_models import build, create_ops


def portable(sql):
    """BigQuery transaction → DuckDB: ASSERT as error(), project prefixes as schemas."""
    sql = sql.replace("@publication_id", "'pub-1'")
    sql = re.sub(r"ASSERT (.*?) AS '([^']*)';", r"SELECT CASE WHEN \1 THEN 1 ELSE error('\2') END;",
                 sql, flags=re.S)
    sql = re.sub(r"FORMAT\('Datos validados.*?\)\),\n", "'etiqueta',\n", sql, flags=re.S)
    sql = re.sub(r"FORMAT\('Encuestas NPS.*?\)\)\nFROM", "'etiqueta nps'\nFROM", sql, flags=re.S)
    sql = sql.replace("`demo-project.ecobottle_bi.", "`bi.").replace("`demo-project.ecobottle_analytics.", "`")
    sql = sql.replace("`demo-project.ecobottle_ops.", "`")
    return ";\n".join(transpile(sql, read="bigquery", write="duckdb"))


class PublicationTransactionTests(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect(":memory:")
        self.addCleanup(self.con.close)
        load_exports(self.con, ROOT / "dw")
        create_ops(self.con)
        build(self.con, SEED_PATH)
        self.con.execute("create schema bi")
        for name in KPI_TABLES:
            self.con.execute(f'create table bi."{name}" as select * from "{name}" where false')
        self.con.execute(f"""create table bi.{PUBLICATION} as select *, '' as publication_id,
            current_timestamp as published_at, '' as etiqueta, '' as etiqueta_nps
            from {PUBLICATION} where false""")
        self.sql = portable(publication_sql("demo-project"))

    def published(self):
        return {name: self.con.execute(f'select * from bi."{name}" order by all').fetchall()
                for name in (*KPI_TABLES, PUBLICATION)}

    def test_commit_publishes_every_kpi_table_and_one_publication_row(self):
        self.con.execute(self.sql)
        for name in KPI_TABLES:
            source = self.con.execute(f'select * from "{name}" order by all').fetchall()
            self.assertEqual(self.published()[name], source, name)
        row = self.con.execute(f"select datos_hasta, publication_id from bi.{PUBLICATION}").fetchall()
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0][1], "pub-1")

    def test_failure_mid_transaction_keeps_the_previous_publication(self):
        self.con.execute(self.sql)
        before = self.published()
        self.con.execute("alter table bi.kpi_ranking alter column posicion set not null")
        self.con.execute("update kpi_ranking set posicion = null where posicion = 1")
        self.con.execute("update kpi_sales set pedidos = pedidos + 1")
        with self.assertRaises(duckdb.Error):
            self.con.execute(self.sql)
        self.con.execute("rollback")
        self.assertEqual(self.published(), before, "kpi_sales no puede quedar publicado a medias")

    def test_stale_build_is_refused_after_a_new_validation(self):
        self.con.execute(self.sql)
        before = self.published()
        # Se validó un lote nuevo pero la capa KPI no se reconstruyó: no se publica.
        self.con.execute("insert into daily_batches values ('2026-11-09', 'sha', '{}', 'complete')")
        self.con.execute("insert into daily_validations values ('2026-11-09', 'sha', current_timestamp)")
        with self.assertRaisesRegex(duckdb.Error, "Rebuild the KPI layer"):
            self.con.execute(self.sql)
        self.con.execute("rollback")
        self.assertEqual(self.published(), before)


class PublishGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "run_results.json"
        self.now = datetime.now(timezone.utc)
        self.artifact = {"metadata": {"generated_at": self.now.isoformat()},
                         "results": [{"unique_id": node, "status": "pass"} for node in sorted(REQUIRED_NODES)]}
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.artifact))

    def config(self, existing=()):
        config = Mock(project="demo-project", location="US")
        client = config.client.return_value
        client.get_dataset.return_value = SimpleNamespace(location="US")
        client.list_tables.return_value = [SimpleNamespace(table_id=name) for name in existing]
        schema = [bigquery.SchemaField("context_id", "STRING")]
        client.get_table.side_effect = lambda name: SimpleNamespace(
            schema=schema + ([bigquery.SchemaField("publication_id", "STRING"),
                              bigquery.SchemaField("published_at", "TIMESTAMP"),
                              bigquery.SchemaField("etiqueta", "STRING"),
                              bigquery.SchemaField("etiqueta_nps", "STRING")]
                             if name.endswith(f"ecobottle_bi.{PUBLICATION}") else []),
            table_type="TABLE")
        return config

    def test_only_fresh_successful_kpi_builds_are_accepted(self):
        check_build(self.path, self.now)
        for status in ("error", "fail", "skipped", "warn"):
            self.artifact["results"][0]["status"] = status
            self.save()
            with self.assertRaises(ValueError):
                check_build(self.path, self.now)
        self.artifact["results"] = [r for r in self.artifact["results"]
                                    if r["unique_id"] != "test.ecobottle.kpi_batch_increment"]
        for result in self.artifact["results"]:
            result["status"] = "pass"
        self.save()
        with self.assertRaisesRegex(ValueError, "kpi_batch_increment"):
            check_build(self.path, self.now)

    def test_stale_results_fail_before_cloud_access(self):
        for delta in (timedelta(hours=-3), timedelta(hours=1)):
            self.artifact["metadata"]["generated_at"] = (self.now + delta).isoformat()
            self.save()
            config = self.config()
            with self.assertRaises(ValueError):
                publish(config, self.path)
            config.client.assert_not_called()

    def test_one_transaction_guards_before_any_delete(self):
        sql = publication_sql("demo-project")
        self.assertEqual((sql.count("BEGIN TRANSACTION;"), sql.count("COMMIT TRANSACTION;")), (1, 1))
        self.assertLess(sql.rindex("ASSERT"), sql.index("DELETE FROM"))
        for name in (*KPI_TABLES, PUBLICATION):
            self.assertIn(f"INSERT INTO `demo-project.ecobottle_bi.{name}`", sql)
        self.assertIn("v.fingerprint = b.fingerprint", sql)

    def test_views_filter_facts_by_published_days(self):
        views = view_sql("demo-project")
        self.assertEqual(set(views), {*FACT_DATE_KEYS, *DIMENSIONS, "dim_date"})
        for name, key in FACT_DATE_KEYS.items():
            self.assertIn(f"f.{key} IN", views[name])
            self.assertIn("ecobottle_bi.kpi_covered_days", views[name])
        self.assertIn("MAX(date_value)", views["dim_date"])

    def test_first_publication_creates_tables_then_commits_and_refreshes_views(self):
        config = self.config()
        publish(config, self.path)
        self.assertEqual(config.client.return_value.create_table.call_count, len(KPI_TABLES) + 1)
        sqls = [call.args[1] for call in config.query.call_args_list]
        self.assertIn("BEGIN TRANSACTION", sqls[0])
        self.assertEqual(config.query.call_args_list[0].args[2][0].name, "publication_id")
        self.assertTrue(all(sql.startswith("CREATE OR REPLACE VIEW") for sql in sqls[1:]))

    def test_location_or_schema_drift_never_publish(self):
        config = self.config()
        config.client.return_value.get_dataset.return_value.location = "EU"
        with self.assertRaises(ValueError):
            publish(config, self.path)
        config.query.assert_not_called()
        config = self.config(existing=("kpi_sales",))
        original = config.client.return_value.get_table.side_effect
        config.client.return_value.get_table.side_effect = lambda name: (
            SimpleNamespace(schema=[], table_type="TABLE") if name.endswith("ecobottle_bi.kpi_sales")
            else original(name))
        with self.assertRaisesRegex(ValueError, "kpi_sales"):
            publish(config, self.path)
        config.query.assert_not_called()
        config.client.return_value.create_table.assert_not_called()


if __name__ == "__main__":
    unittest.main()
