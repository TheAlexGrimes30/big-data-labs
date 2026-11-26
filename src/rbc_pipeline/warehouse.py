"""Transactional PostgreSQL jobs shared by Airflow and local verification."""

import logging
import os
from contextlib import closing, contextmanager
from pathlib import Path

import psycopg2

from .config import DATASETS, postgres_kwargs

LOG = logging.getLogger(__name__)
SQL_DIR = Path(os.getenv("RBC_SQL_DIR", Path(__file__).resolve().parents[2] / "sql"))
# Serialize the three jobs even if they are triggered manually.
WAREHOUSE_LOCK = 4620930


@contextmanager
def warehouse_cursor():
    with closing(psycopg2.connect(**postgres_kwargs())) as connection:
        with connection.cursor() as cursor:
            # Acquire the session lock before taking the transaction snapshot.
            connection.autocommit = True
            cursor.execute("SELECT pg_advisory_lock(%s)", (WAREHOUSE_LOCK,))
            connection.set_session(isolation_level="REPEATABLE READ", autocommit=False)
            with connection:
                yield cursor


def execute_sql(cursor, name, params=None):
    LOG.info("Running %s", name)
    cursor.execute((SQL_DIR / name).read_text(encoding="utf-8"), params)


def load_dds() -> int:
    with warehouse_cursor() as cursor:
        for dataset in DATASETS:
            table = f"ods.raw_{dataset}"
            cursor.execute("SELECT to_regclass(%s)", (table,))
            if cursor.fetchone()[0] is None:
                raise RuntimeError(f"Missing {table}. Complete the corresponding ODS DAG first.")
        execute_sql(cursor, "dds_schema.sql")
        execute_sql(cursor, "dds_clean.sql")
        batch_id, loaded_at = cursor.fetchone()
        execute_sql(cursor, "dds_load.sql", {"loaded_at": loaded_at})
    LOG.info("DDS batch %s committed", batch_id)
    return batch_id


def latest_batch(cursor) -> int:
    cursor.execute("SELECT to_regclass('dds.load_batch')")
    if cursor.fetchone()[0] is not None:
        cursor.execute("SELECT max(batch_id) FROM dds.load_batch")
        batch_id = cursor.fetchone()[0]
        if batch_id is not None:
            return batch_id
    raise RuntimeError("Run the DDS load before checking quality or building marts.")


def check_quality() -> int:
    with warehouse_cursor() as cursor:
        batch_id = latest_batch(cursor)
        execute_sql(cursor, "dq_checks.sql", {"batch_id": batch_id})
        results = cursor.fetchall()

    errors = []
    for name, severity, observed, expected, passed in results:
        level = logging.INFO if passed else (logging.ERROR if severity == "error" else logging.WARNING)
        LOG.log(level, "Batch %s, %s: observed=%s, expected=%s", batch_id, name, observed, expected)
        if not passed and severity == "error":
            errors.append(name)
    if errors:
        raise RuntimeError(f"DDS batch {batch_id} failed quality checks: {', '.join(errors)}")
    return batch_id


def load_marts() -> int:
    with warehouse_cursor() as cursor:
        batch_id = latest_batch(cursor)
        cursor.execute(
            "SELECT count(*) > 0 AND bool_and(passed) "
            "FROM dds.dq_result WHERE batch_id = %s AND severity = 'error'",
            (batch_id,),
        )
        if not cursor.fetchone()[0]:
            raise RuntimeError(f"DDS batch {batch_id} must pass quality checks before publishing marts.")
        execute_sql(cursor, "dm_load.sql")
    LOG.info("Data marts for DDS batch %s committed", batch_id)
    return batch_id
