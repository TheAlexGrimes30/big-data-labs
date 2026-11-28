from datetime import datetime, timezone

from airflow.sdk import dag, task

from rbc_pipeline.assets import DDS_APPROVED, MARTS_READY
from rbc_pipeline.warehouse import load_marts


@dag(
    dag_id="rbc_dm",
    start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
    schedule=[DDS_APPROVED],
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1},
    tags=["RBC", "lab3", "DM"],
)
def pipeline():
    @task(outlets=[MARTS_READY])
    def build_marts():
        return load_marts()

    build_marts()


rbc_dm = pipeline()
