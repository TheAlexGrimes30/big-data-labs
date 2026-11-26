from datetime import datetime, timezone

from airflow.sdk import dag, task

from rbc_pipeline.assets import DDS_READY, ODS_ASSETS
from rbc_pipeline.warehouse import load_dds


@dag(
    dag_id="rbc_dds",
    start_date=datetime(2026, 10, 1, tzinfo=timezone.utc),
    schedule=ODS_ASSETS["news_metadata"] & ODS_ASSETS["news_content"] & ODS_ASSETS["categories"],
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1},
    tags=["RBC", "lab2", "DDS"],
)
def pipeline():
    @task(outlets=[DDS_READY])
    def build_dds():
        return load_dds()

    build_dds()


rbc_dds = pipeline()
