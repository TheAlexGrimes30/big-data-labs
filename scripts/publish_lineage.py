"""Register real PostgreSQL tables and their transformation edges in OpenMetadata."""

import base64
import os
from collections import defaultdict
from contextlib import closing

import psycopg2
import requests

from rbc_pipeline.config import postgres_kwargs

BASE = os.getenv("OPENMETADATA_URL", "http://localhost:8585").rstrip("/")
SERVICE = "rbc-postgres"
DATA_TYPES = {
    "text": "TEXT",
    "bigint": "BIGINT",
    "integer": "INT",
    "boolean": "BOOLEAN",
    "jsonb": "JSON",
    "date": "DATE",
    "timestamp with time zone": "TIMESTAMP",
    "numeric": "DECIMAL",
}

EDGES = (
    ("ods.raw_news_metadata", "dds.dim_article", "Канонизация URL и история изменений заголовка, категории и источника"),
    ("ods.raw_news_metadata", "dds.dim_category", "Рубрики публикаций, включая отсутствующие в справочнике ODS"),
    ("ods.raw_news_metadata", "dds.dim_publisher", "Извлечение названия источника"),
    ("ods.raw_categories", "dds.dim_category", "Очистка названий категорий"),
    ("dds.dim_category", "dds.dim_article", "Назначение ключа рубрики"),
    ("dds.dim_publisher", "dds.dim_article", "Назначение ключа источника"),
    ("ods.raw_news_metadata", "dds.fact_news", "Дата публикации и привязка по каноническому URL"),
    ("ods.raw_news_content", "dds.fact_news", "Статус, время сбора и длина очищенного текста"),
    ("dds.dim_article", "dds.fact_news", "Ключ действующей версии публикации"),
    ("dds.dim_content_status", "dds.fact_news", "Допустимые коды результата загрузки текста"),
    ("dds.fact_news", "dds.agg_daily_category", "Подсчёт публикаций по дням МСК"),
    ("dds.dim_article", "dds.agg_daily_category", "Рубрика действующей версии публикации"),
    ("dds.agg_daily_category", "dm.news_by_day", "Сумма количества по всем рубрикам за день"),
    ("dds.fact_news", "dm.news_by_category", "Подсчёт публикаций по рубрикам"),
    ("dds.dim_article", "dm.news_by_category", "Привязка публикации к рубрике"),
    ("dds.dim_category", "dm.news_by_category", "Название рубрики"),
    ("dds.fact_news", "dm.content_coverage", "Подсчёт публикаций по результату загрузки текста"),
    ("dds.dim_content_status", "dm.content_coverage", "Подпись результата загрузки для дашборда"),
    ("dds.fact_news", "dm.text_length_by_category", "Среднее число символов среди успешно загруженных текстов"),
    ("dds.dim_article", "dm.text_length_by_category", "Привязка публикации к рубрике"),
    ("dds.dim_category", "dm.text_length_by_category", "Название рубрики"),
    ("dds.fact_news", "dm.news_by_hour", "Подсчёт публикаций по часам суток МСК"),
)


def request(session, method, resource, payload=None, optional=False):
    response = session.request(method, f"{BASE}/api/v1/{resource}", json=payload, timeout=45)
    if optional and response.status_code == 404:
        return None
    response.raise_for_status()
    return response.json() if response.content else None


def ensure_entity(session, endpoint, fqn, payload):
    return (
        request(session, "GET", f"{endpoint}/name/{fqn}", optional=True)
        or request(session, "PUT", endpoint, payload)
    )


def read_columns(settings):
    wanted = {name for source, target, _ in EDGES for name in (source, target)}
    columns = defaultdict(list)
    with closing(psycopg2.connect(**settings)) as conn, conn.cursor() as cursor:
        cursor.execute("""
            SELECT table_schema || '.' || table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema IN ('ods', 'dds', 'dm')
            ORDER BY table_schema, table_name, ordinal_position
        """)
        for table, name, data_type in cursor:
            if table in wanted:
                columns[table].append({"name": name, "dataType": DATA_TYPES[data_type]})
    missing = wanted - columns.keys()
    if missing:
        raise RuntimeError(f"Complete the ODS, DDS and DM runs first. Missing: {', '.join(sorted(missing))}")
    return columns


def publish_tables(session, settings, columns):
    database_fqn = f"{SERVICE}.{settings['dbname']}"
    ensure_entity(session, "services/databaseServices", SERVICE, {
        "name": SERVICE,
        "serviceType": "Postgres",
        "connection": {"config": {
            "type": "Postgres",
            "username": settings["user"],
            "authType": {"password": settings["password"]},
            "hostPort": f"{settings['host']}:{settings['port']}",
            "database": settings["dbname"],
        }},
    })
    ensure_entity(session, "databases", database_fqn, {
        "name": settings["dbname"], "service": SERVICE,
    })
    for schema in sorted({name.split(".")[0] for name in columns}):
        ensure_entity(session, "databaseSchemas", f"{database_fqn}.{schema}", {
            "name": schema, "database": database_fqn,
        })
    tables = {}
    for name, table_columns in columns.items():
        schema, table = name.split(".")
        tables[name] = ensure_entity(session, "tables", f"{database_fqn}.{name}", {
            "name": table,
            "databaseSchema": f"{database_fqn}.{schema}",
            "columns": table_columns,
        })["id"]
    return tables


def main():
    settings = postgres_kwargs()
    columns = read_columns(settings)
    with requests.Session() as session:
        token = request(session, "POST", "users/login", {
            "email": os.getenv("OPENMETADATA_EMAIL", "admin@open-metadata.org"),
            "password": base64.b64encode(os.getenv("OPENMETADATA_PASSWORD", "admin").encode()).decode(),
        })["accessToken"]
        session.headers["Authorization"] = f"Bearer {token}"
        tables = publish_tables(session, settings, columns)
        for source, target, description in EDGES:
            request(session, "PUT", "lineage", {"edge": {
                "fromEntity": {"id": tables[source], "type": "table"},
                "toEntity": {"id": tables[target], "type": "table"},
                "lineageDetails": {"description": description, "source": "Manual"},
            }})
        request(session, "GET", f"lineage/table/{tables['dds.fact_news']}")
    print(f"OpenMetadata: {len(tables)} таблиц, {len(EDGES)} связей.")
    print(f"Граф: /table/{SERVICE}.{settings['dbname']}.dds.fact_news/lineage")


if __name__ == "__main__":
    main()
