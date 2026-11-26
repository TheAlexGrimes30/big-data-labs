CREATE TEMP TABLE stage_metadata ON COMMIT DROP AS
SELECT row_id, loaded_at,
       dds.rbc_url(row_id) AS url,
       NULLIF(btrim(regexp_replace(payload->>'title', '[[:space:]]+', ' ', 'g')), '') AS title,
       COALESCE(
           NULLIF(btrim(regexp_replace(payload->>'category', '[[:space:]]+', ' ', 'g')), ''),
           NULLIF(btrim(regexp_replace(category, '[[:space:]]+', ' ', 'g')), ''),
           'Без категории'
       ) AS category,
       COALESCE(NULLIF(btrim(payload->>'source'), ''), 'РБК') AS publisher,
       NULLIF(btrim(payload->>'published_at'), '') AS published_input,
       dds.rbc_timestamp(payload->>'published_at') AS published_at,
       dds.rbc_timestamp(payload->>'scraped_at') AS scraped_at
FROM ods.raw_news_metadata;

CREATE TEMP TABLE stage_content ON COMMIT DROP AS
SELECT DISTINCT ON (url) url,
       COALESCE(NULLIF(lower(btrim(payload->>'content_status')), ''), 'unknown') AS status,
       NULLIF(char_length(regexp_replace(payload->>'content', '^[[:space:]]+|[[:space:]]+$', '', 'g')), 0) AS content_chars,
       dds.rbc_timestamp(payload->>'scraped_at') AS scraped_at
FROM (
    SELECT row_id, loaded_at, payload, dds.rbc_url(row_id) AS url
    FROM ods.raw_news_content
) AS normalized
ORDER BY url, loaded_at DESC, row_id;

CREATE TEMP TABLE stage_news ON COMMIT DROP AS
WITH metadata AS (
    SELECT DISTINCT ON (url) *
    FROM stage_metadata
    WHERE url ~* '^https://([a-z0-9-]+\.)*rbc\.ru/[^[:space:]]+$' AND title IS NOT NULL
    ORDER BY url, loaded_at DESC, row_id
)
SELECT m.url, m.title, m.category, m.publisher, m.published_at,
       CASE WHEN c.url IS NULL THEN m.scraped_at ELSE c.scraped_at END AS scraped_at,
       CASE
           WHEN c.url IS NULL THEN 'missing'
           WHEN c.status IN ('ok', 'error', 'unavailable') THEN c.status
           ELSE 'unknown'
       END AS content_status,
       c.content_chars
FROM metadata m
LEFT JOIN stage_content c ON c.url = m.url;

INSERT INTO dds.load_batch (loaded_at, source_stats)
SELECT clock_timestamp(), jsonb_build_object(
    'ods_metadata', (SELECT count(*) FROM stage_metadata),
    'invalid_metadata', (SELECT count(*) FROM stage_metadata
        WHERE url IS NULL OR url !~* '^https://([a-z0-9-]+\.)*rbc\.ru/[^[:space:]]+$' OR title IS NULL),
    'canonical_articles', (SELECT count(*) FROM stage_news),
    'invalid_publication_times', (SELECT count(*) FROM stage_metadata
        WHERE published_input IS NOT NULL AND published_at IS NULL),
    'unlisted_categories', (
        SELECT count(DISTINCT n.category)
        FROM stage_news n
        WHERE NOT EXISTS (
            SELECT 1 FROM ods.raw_categories c
            WHERE btrim(regexp_replace(c.category, '[[:space:]]+', ' ', 'g')) = n.category
        )
    )
)
RETURNING batch_id, loaded_at;
