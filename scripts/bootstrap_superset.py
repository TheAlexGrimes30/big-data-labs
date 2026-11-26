"""Create or update the RBC News dashboard after the first DM run."""

import json
import os

import requests
from sqlalchemy.engine import URL

from rbc_pipeline.config import postgres_kwargs

BASE = os.getenv("SUPERSET_URL", "http://localhost:8088").rstrip("/")
SLUG = "rbc-news"
TITLE = "Новости РБК"
DATABASE = "Новости РБК · PostgreSQL"


def request(session, method, resource, **kwargs):
    response = session.request(method, f"{BASE}/api/v1/{resource}", timeout=45, **kwargs)
    response.raise_for_status()
    return response.json()


def find(session, resource, **values):
    query = {
        "page_size": 100,
        "filters": [{"col": key, "opr": "eq", "value": value} for key, value in values.items()],
    }
    return request(session, "GET", resource + "/", params={"q": json.dumps(query)})["result"]


def save(session, resource, payload, existing=None):
    if existing is not None:
        request(session, "PUT", f"{resource}/{existing}", json=payload)
        return existing
    return request(session, "POST", resource + "/", json=payload)["id"]


def database_id(session):
    settings = postgres_kwargs()
    url = URL.create(
        "postgresql+psycopg2",
        username=settings["user"],
        password=settings["password"],
        host=settings["host"],
        port=settings["port"],
        database=settings["dbname"],
    )
    existing = find(session, "database", database_name=DATABASE)
    return save(session, "database", {
        "database_name": DATABASE,
        "sqlalchemy_uri": url.render_as_string(hide_password=False),
    }, existing[0]["id"] if existing else None)


def dataset_id(session, database, table):
    for dataset in find(session, "dataset", table_name=table):
        if dataset["schema"] == "dm" and dataset["database"]["id"] == database:
            return dataset["id"]
    return save(session, "dataset", {"database": database, "schema": "dm", "table_name": table})


def metric(column, aggregate, label):
    return {
        "expressionType": "SIMPLE",
        "column": {"column_name": column},
        "aggregate": aggregate,
        "label": label,
        "hasCustomLabel": True,
    }


def save_chart(session, dashboard, dataset, name, viz_type, dimension, measure, options, order, limit):
    datasource = f"{dataset}__table"
    form = {
        "datasource": datasource,
        "viz_type": viz_type,
        "time_range": "No filter",
        "row_limit": limit,
        **options,
    }
    context = {
        "datasource": {"id": dataset, "type": "table"},
        "force": False,
        "queries": [{
            "columns": [dimension],
            "metrics": options.get("metrics", [measure]),
            "orderby": [order],
            "order_desc": not order[1],
            "row_limit": limit,
            "time_range": "No filter",
        }],
        "form_data": form,
        "result_format": "json",
        "result_type": "full",
    }
    charts = find(session, "chart", slice_name=name)
    existing = next((chart["id"] for chart in charts if chart["datasource_id"] == dataset), None)
    chart_id = save(session, "chart", {
        "slice_name": name,
        "viz_type": viz_type,
        "datasource_id": dataset,
        "datasource_type": "table",
        "dashboards": [dashboard],
        "params": json.dumps(form, ensure_ascii=False),
        "query_context": json.dumps(context, ensure_ascii=False),
    }, existing)
    data = request(session, "GET", f"chart/{chart_id}/data/", params={"force": "true"})
    rows = data["result"][0]["data"]
    print(f"График {chart_id} «{name}»: строк в запросе — {len(rows)}")
    return chart_id, name


def create_charts(session, database, dashboard):
    count = metric("article_count", "SUM", "Публикации")
    avg_chars = metric("average_chars", "MAX", "Символов в среднем")
    bar = "echarts_timeseries_bar"
    return [
        save_chart(session, dashboard, dataset_id(session, database, "news_by_category"),
                   "РБК · Публикации по категориям", bar, "category", count, {
                       "x_axis": "category", "metrics": [count], "groupby": [],
                       "order_desc": True, "show_legend": False, "x_axis_title": "Рубрика",
                   }, [count, False], 12),
        save_chart(session, dashboard, dataset_id(session, database, "news_by_day"),
                   "РБК · Динамика публикаций", "echarts_timeseries_line", "publication_date", count, {
                       "x_axis": "publication_date", "metrics": [count], "groupby": [],
                       "show_legend": False, "x_axis_title": "Дата (МСК)",
                   }, ["publication_date", True], 10000),
        save_chart(session, dashboard, dataset_id(session, database, "content_coverage"),
                   "РБК · Результат загрузки текста", "pie", "content_status", count, {
                       "groupby": ["content_status"], "metric": count,
                       "show_legend": True, "show_labels": True, "label_type": "key_percent",
                   }, [count, False], 10),
        save_chart(session, dashboard, dataset_id(session, database, "text_length_by_category"),
                   "РБК · Средняя длина текста", "table", "category", avg_chars, {
                       "query_mode": "aggregate", "groupby": ["category"], "metrics": [avg_chars, count],
                       "timeseries_limit_metric": avg_chars, "order_desc": True, "page_length": 10,
                   }, [avg_chars, False], 1000),
        save_chart(session, dashboard, dataset_id(session, database, "news_by_hour"),
                   "РБК · Публикации по часам", bar, "publication_hour", count, {
                       "x_axis": "publication_hour", "metrics": [count], "groupby": [],
                       "show_legend": False, "x_axis_title": "Час (МСК)",
                   }, ["publication_hour", True], 24),
    ]


def dashboard_position(charts):
    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"id": "ROOT_ID", "type": "ROOT", "children": ["GRID_ID"]},
        "GRID_ID": {"id": "GRID_ID", "type": "GRID", "children": [], "parents": ["ROOT_ID"]},
        "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": TITLE}},
    }
    for index, row in enumerate((charts[:2], charts[2:4], charts[4:])):
        row_id = f"ROW-RBC-{index}"
        position["GRID_ID"]["children"].append(row_id)
        parents = ["ROOT_ID", "GRID_ID"]
        position[row_id] = {
            "id": row_id, "type": "ROW", "children": [], "parents": parents,
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        }
        for chart_id, name in row:
            node_id = f"CHART-RBC-{chart_id}"
            position[row_id]["children"].append(node_id)
            position[node_id] = {
                "id": node_id, "type": "CHART", "children": [], "parents": [*parents, row_id],
                "meta": {"chartId": chart_id, "sliceName": name, "width": 12 // len(row), "height": 48},
            }
    return json.dumps(position, ensure_ascii=False)


def main():
    with requests.Session() as session:
        token = request(session, "POST", "security/login", json={
            "username": os.getenv("SUPERSET_USERNAME", "admin"),
            "password": os.getenv("SUPERSET_PASSWORD", "admin"),
            "provider": "db",
        })["access_token"]
        session.headers.update({"Authorization": f"Bearer {token}", "Referer": BASE})
        session.headers["X-CSRFToken"] = request(session, "GET", "security/csrf_token/")["result"]

        database = database_id(session)
        existing = find(session, "dashboard", slug=SLUG)
        dashboard = existing[0]["id"] if existing else save(session, "dashboard", {
            "dashboard_title": TITLE, "slug": SLUG,
        })
        charts = create_charts(session, database, dashboard)
        save(session, "dashboard", {
            "position_json": dashboard_position(charts),
            "published": True,
        }, dashboard)
    print(f"Дашборд: /superset/dashboard/{SLUG}/")


if __name__ == "__main__":
    main()
