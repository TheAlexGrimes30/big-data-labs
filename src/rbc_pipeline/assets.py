from airflow.sdk import Asset

ODS_ASSETS = {
    dataset: Asset(f"postgres://postgres-ods/ods/ods/raw_{dataset}")
    for dataset in ("news_metadata", "news_content", "categories")
}
DDS_READY = Asset("postgres://postgres-ods/ods/dds/fact_news")
DDS_APPROVED = Asset("postgres://postgres-ods/ods/dds/dq_result")
MARTS_READY = Asset("postgres://postgres-ods/ods/dm/rbc_news")
