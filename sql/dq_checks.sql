WITH stats AS (
    SELECT source_stats AS s
    FROM dds.load_batch WHERE batch_id = %(batch_id)s
),
measurements (check_name, severity, observed, expected) AS (
    SELECT 'metadata_not_empty', 'error', LEAST((s->>'ods_metadata')::bigint, 1), 1
    FROM stats
    UNION ALL
    SELECT 'invalid_metadata', 'error', (s->>'invalid_metadata')::bigint, 0 FROM stats
    UNION ALL
    SELECT 'fact_matches_ods', 'error', (SELECT count(*) FROM dds.fact_news),
           (s->>'canonical_articles')::bigint FROM stats
    UNION ALL
    SELECT 'duplicate_urls_collapsed', 'warning',
           (s->>'ods_metadata')::bigint - (s->>'invalid_metadata')::bigint - (s->>'canonical_articles')::bigint, 0 FROM stats
    UNION ALL
    SELECT 'invalid_publication_times', 'warning', (s->>'invalid_publication_times')::bigint, 0 FROM stats
    UNION ALL
    SELECT 'unlisted_categories', 'warning', (s->>'unlisted_categories')::bigint, 0 FROM stats
    UNION ALL
    SELECT 'facts_point_to_current_versions', 'error', count(*), 0
    FROM dds.fact_news JOIN dds.dim_article USING (article_id) WHERE valid_to IS NOT NULL
    UNION ALL
    SELECT 'one_current_version_per_url', 'error', count(*), 0
    FROM (
        SELECT url FROM dds.dim_article
        GROUP BY url HAVING count(*) FILTER (WHERE valid_to IS NULL) <> 1
    ) AS invalid
    UNION ALL
    SELECT 'scd_has_no_overlaps', 'error', count(*), 0
    FROM (
        SELECT valid_from, row_number() OVER w AS version_no, lag(valid_to) OVER w AS previous_end
        FROM dds.dim_article
        WINDOW w AS (PARTITION BY url ORDER BY valid_from)
    ) versions
    WHERE version_no > 1 AND (previous_end IS NULL OR previous_end > valid_from)
    UNION ALL
    SELECT 'successful_content_has_text', 'error', count(*), 0
    FROM dds.fact_news WHERE content_status = 'ok' AND content_chars IS NULL
    UNION ALL
    SELECT 'publication_without_date', 'warning', count(*), 0
    FROM dds.fact_news WHERE published_at IS NULL
    UNION ALL
    SELECT 'articles_without_text', 'warning', count(*), 0
    FROM dds.fact_news WHERE content_chars IS NULL
    UNION ALL
    SELECT 'missing_or_unknown_content_status', 'warning', count(*), 0
    FROM dds.fact_news WHERE content_status IN ('missing', 'unknown')
    UNION ALL
    SELECT 'scraped_before_publication', 'warning', count(*), 0
    FROM dds.fact_news WHERE scraped_at < published_at
    UNION ALL
    SELECT 'daily_aggregate_matches_fact', 'error',
           (SELECT COALESCE(sum(article_count), 0)::bigint FROM dds.agg_daily_category),
           (SELECT count(*) FROM dds.fact_news WHERE published_at IS NOT NULL)
)
INSERT INTO dds.dq_result (batch_id, check_name, severity, observed, expected, passed)
SELECT %(batch_id)s, check_name, severity, observed, expected, observed = expected
FROM measurements
ON CONFLICT (batch_id, check_name) DO UPDATE
SET severity = EXCLUDED.severity, observed = EXCLUDED.observed, expected = EXCLUDED.expected,
    passed = EXCLUDED.passed, checked_at = EXCLUDED.checked_at
RETURNING check_name, severity, observed, expected, passed;
