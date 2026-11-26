from datetime import datetime, timezone

from airflow.sdk import dag, task

from rbc_pipeline.assets import DDS_APPROVED, DDS_READY
from rbc_pipeline.warehouse import check_quality


@dag(
    dag_id="rbc_dq",
    start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
    schedule=[DDS_READY],
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1},
    tags=["RBC", "lab2", "DQ"],
)
def pipeline():
    @task(outlets=[DDS_APPROVED])
    def verify_dds():
        return check_quality()

    verify_dds()


rbc_dq = pipeline()
