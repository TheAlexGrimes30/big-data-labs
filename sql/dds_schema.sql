CREATE SCHEMA IF NOT EXISTS dds;

CREATE TABLE IF NOT EXISTS dds.dim_category (
    category_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS dds.dim_publisher (
    publisher_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS dds.dim_content_status (
    code text PRIMARY KEY,
    label text NOT NULL
);

INSERT INTO dds.dim_content_status (code, label) VALUES
    ('ok', 'Получен'),
    ('error', 'Ошибка загрузки'),
    ('unavailable', 'Недоступен'),
    ('missing', 'Нет записи ODS'),
    ('unknown', 'Неизвестный статус')
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS dds.dim_article (
    article_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    url text NOT NULL,
    title text NOT NULL,
    category_id bigint NOT NULL REFERENCES dds.dim_category,
    publisher_id bigint NOT NULL REFERENCES dds.dim_publisher,
    valid_from timestamptz NOT NULL,
    valid_to timestamptz,
    CHECK (valid_to IS NULL OR valid_from < valid_to),
    UNIQUE (url, valid_from)
);

CREATE UNIQUE INDEX IF NOT EXISTS dim_article_one_current
    ON dds.dim_article (url) WHERE valid_to IS NULL;

CREATE TABLE IF NOT EXISTS dds.fact_news (
    article_id bigint PRIMARY KEY REFERENCES dds.dim_article,
    published_at timestamptz,
    scraped_at timestamptz,
    content_status text NOT NULL REFERENCES dds.dim_content_status,
    content_chars integer CHECK (content_chars > 0)
);

CREATE TABLE IF NOT EXISTS dds.agg_daily_category (
    publication_date date,
    category_id bigint REFERENCES dds.dim_category,
    article_count bigint NOT NULL,
    PRIMARY KEY (publication_date, category_id)
);

CREATE TABLE IF NOT EXISTS dds.load_batch (
    batch_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    loaded_at timestamptz NOT NULL,
    source_stats jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS dds.dq_result (
    batch_id bigint NOT NULL REFERENCES dds.load_batch,
    check_name text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('error', 'warning')),
    observed bigint NOT NULL,
    expected bigint NOT NULL,
    passed boolean NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, check_name)
);

CREATE OR REPLACE FUNCTION dds.rbc_url(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT
AS $$
    SELECT 'https://' || lower(parts[1]) || rtrim(parts[2], '/')
    FROM regexp_match(btrim(value), '^https?://([^/?#]+)([^?#]*)[?#]?.*$', 'i') AS parts
$$;

CREATE OR REPLACE FUNCTION dds.rbc_timestamp(value text) RETURNS timestamptz
LANGUAGE sql STABLE STRICT
AS $$
    SELECT CASE
        WHEN btrim(value) ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$'
             AND pg_input_is_valid(btrim(value), 'timestamptz')
            THEN btrim(value)::timestamptz
    END
$$;
