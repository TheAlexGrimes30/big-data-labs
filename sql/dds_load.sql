INSERT INTO dds.dim_category (name)
SELECT btrim(regexp_replace(category, '[[:space:]]+', ' ', 'g'))
FROM ods.raw_categories
WHERE category ~ '[^[:space:]]'
UNION
SELECT category FROM stage_news
ON CONFLICT (name) DO NOTHING;

INSERT INTO dds.dim_publisher (name)
SELECT DISTINCT publisher FROM stage_news
ON CONFLICT (name) DO NOTHING;

CREATE TEMP TABLE stage_articles ON COMMIT DROP AS
SELECT n.url, n.title, c.category_id, p.publisher_id
FROM stage_news n
JOIN dds.dim_category c ON c.name = n.category
JOIN dds.dim_publisher p ON p.name = n.publisher;

UPDATE dds.dim_article a
SET valid_to = %(loaded_at)s
FROM stage_articles s
WHERE a.url = s.url AND a.valid_to IS NULL
  AND (a.title, a.category_id, a.publisher_id)
      IS DISTINCT FROM (s.title, s.category_id, s.publisher_id);

INSERT INTO dds.dim_article (url, title, category_id, publisher_id, valid_from)
SELECT s.url, s.title, s.category_id, s.publisher_id, %(loaded_at)s
FROM stage_articles s
WHERE NOT EXISTS (
    SELECT 1 FROM dds.dim_article a WHERE a.url = s.url AND a.valid_to IS NULL
);

DELETE FROM dds.fact_news;
INSERT INTO dds.fact_news (article_id, published_at, scraped_at, content_status, content_chars)
SELECT a.article_id, s.published_at, s.scraped_at, s.content_status, s.content_chars
FROM stage_news s
JOIN dds.dim_article a ON a.url = s.url AND a.valid_to IS NULL;

DELETE FROM dds.agg_daily_category;
INSERT INTO dds.agg_daily_category (publication_date, category_id, article_count)
SELECT (f.published_at AT TIME ZONE 'Europe/Moscow')::date, a.category_id, count(*)
FROM dds.fact_news f
JOIN dds.dim_article a USING (article_id)
WHERE f.published_at IS NOT NULL
GROUP BY 1, 2;
