CREATE SCHEMA IF NOT EXISTS dm;

CREATE TABLE IF NOT EXISTS dm.news_by_category (
    category text PRIMARY KEY,
    article_count bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS dm.news_by_day (
    publication_date date PRIMARY KEY,
    article_count bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS dm.content_coverage (
    content_status text PRIMARY KEY,
    article_count bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS dm.text_length_by_category (
    category text PRIMARY KEY,
    average_chars numeric(12, 1) NOT NULL,
    article_count bigint NOT NULL
);

CREATE TABLE IF NOT EXISTS dm.news_by_hour (
    publication_hour integer PRIMARY KEY CHECK (publication_hour BETWEEN 0 AND 23),
    article_count bigint NOT NULL
);

DELETE FROM dm.news_by_category;
INSERT INTO dm.news_by_category (category, article_count)
SELECT c.name, count(*)
FROM dds.fact_news f
JOIN dds.dim_article a USING (article_id)
JOIN dds.dim_category c USING (category_id)
GROUP BY c.name;

DELETE FROM dm.news_by_day;
INSERT INTO dm.news_by_day (publication_date, article_count)
SELECT publication_date, sum(article_count) FROM dds.agg_daily_category GROUP BY publication_date;

DELETE FROM dm.content_coverage;
INSERT INTO dm.content_coverage (content_status, article_count)
SELECT s.label, count(*)
FROM dds.fact_news f
JOIN dds.dim_content_status s ON s.code = f.content_status
GROUP BY s.label;

DELETE FROM dm.text_length_by_category;
INSERT INTO dm.text_length_by_category (category, average_chars, article_count)
SELECT c.name, round(avg(f.content_chars), 1), count(*)
FROM dds.fact_news f
JOIN dds.dim_article a USING (article_id)
JOIN dds.dim_category c USING (category_id)
WHERE f.content_status = 'ok' AND f.content_chars IS NOT NULL
GROUP BY c.name;

DELETE FROM dm.news_by_hour;
INSERT INTO dm.news_by_hour (publication_hour, article_count)
WITH counts AS (
    SELECT extract(hour FROM published_at AT TIME ZONE 'Europe/Moscow')::int AS hour,
           count(*) AS article_count
    FROM dds.fact_news
    WHERE published_at IS NOT NULL
    GROUP BY 1
)
SELECT h.hour, COALESCE(c.article_count, 0)
FROM generate_series(0, 23) AS h(hour)
LEFT JOIN counts c USING (hour);
