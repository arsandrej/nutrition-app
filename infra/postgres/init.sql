-- NutriAPI PostgreSQL schema
-- Runs once on first container boot via docker-entrypoint-initdb.d

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─────────────────────────────────────────────────────────────────
-- Users
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    email       TEXT        UNIQUE NOT NULL,
    display_name TEXT,
    api_key     TEXT        UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS users_email_idx ON users (email);
CREATE INDEX IF NOT EXISTS users_api_key_idx ON users (api_key);

-- ─────────────────────────────────────────────────────────────────
-- Canonical food records (local mirror of resolved USDA / OFF data)
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS canonical_foods (
    food_id         UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    source          TEXT        NOT NULL CHECK (source IN ('usda', 'openfoodfacts', 'custom')),
    source_id       TEXT,                           -- USDA fdcId or OFF barcode
    canonical_name  TEXT        NOT NULL,
    serving_basis   TEXT        NOT NULL DEFAULT 'per_100g',
    macros          JSONB       NOT NULL DEFAULT '{}',
    micros          JSONB       NOT NULL DEFAULT '{}',
    confidence      NUMERIC(4,3) NOT NULL DEFAULT 1.0,
    cached_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, source_id)
);

CREATE INDEX IF NOT EXISTS canonical_foods_name_idx ON canonical_foods USING gin (to_tsvector('english', canonical_name));
CREATE INDEX IF NOT EXISTS canonical_foods_source_idx ON canonical_foods (source, source_id);

-- ─────────────────────────────────────────────────────────────────
-- User-saved individual foods
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS saved_foods (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    food_id     UUID        NOT NULL REFERENCES canonical_foods (food_id) ON DELETE CASCADE,
    label       TEXT,                   -- user's custom name override
    notes       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, food_id)
);

CREATE INDEX IF NOT EXISTS saved_foods_user_idx ON saved_foods (user_id);

-- ─────────────────────────────────────────────────────────────────
-- Saved recipes
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS saved_recipes (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        REFERENCES users (id) ON DELETE SET NULL,
    recipe_name     TEXT        NOT NULL,
    description     TEXT,
    servings        INT         NOT NULL DEFAULT 1,
    tags            TEXT[]      DEFAULT '{}',
    total_macros    JSONB       NOT NULL DEFAULT '{}',  -- aggregated totals
    per_serving_macros JSONB    NOT NULL DEFAULT '{}',
    total_weight_g  NUMERIC(10,2),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS saved_recipes_user_idx ON saved_recipes (user_id);
CREATE INDEX IF NOT EXISTS saved_recipes_name_idx ON saved_recipes USING gin (to_tsvector('english', recipe_name));

-- ─────────────────────────────────────────────────────────────────
-- Recipe ingredients (join table)
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS recipe_ingredients (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    recipe_id       UUID        NOT NULL REFERENCES saved_recipes (id) ON DELETE CASCADE,
    food_id         UUID        NOT NULL REFERENCES canonical_foods (food_id),
    raw_input       TEXT        NOT NULL,    -- original text e.g. "2 cups cooked rice"
    grams           NUMERIC(10,3) NOT NULL,
    original_amount NUMERIC(10,3),
    original_unit   TEXT,
    conversion_method TEXT,                  -- exact / density_table / piece_table / estimate
    scaled_macros   JSONB       NOT NULL DEFAULT '{}',
    scaled_micros   JSONB       NOT NULL DEFAULT '{}',
    sort_order      INT         NOT NULL DEFAULT 0,
    UNIQUE (recipe_id, sort_order)
);

CREATE INDEX IF NOT EXISTS recipe_ingredients_recipe_idx ON recipe_ingredients (recipe_id);

-- ─────────────────────────────────────────────────────────────────
-- Request audit log
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_logs (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id      TEXT        NOT NULL,
    user_id         UUID        REFERENCES users (id) ON DELETE SET NULL,
    endpoint        TEXT        NOT NULL,
    raw_input       TEXT,
    provider        TEXT,                    -- usda / openfoodfacts / cache
    matched_food_id UUID        REFERENCES canonical_foods (food_id) ON DELETE SET NULL,
    confidence      NUMERIC(4,3),
    response_ms     INT,
    status_code     INT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS audit_logs_request_idx ON audit_logs (request_id);
CREATE INDEX IF NOT EXISTS audit_logs_created_idx ON audit_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS audit_logs_user_idx    ON audit_logs (user_id);

-- ─────────────────────────────────────────────────────────────────
-- Canonical food search cache (deduplicated USDA query → fdcId map)
-- ─────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS food_search_cache (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    query_hash  TEXT        UNIQUE NOT NULL,
    query_text  TEXT        NOT NULL,
    fdc_id      TEXT,
    off_barcode TEXT,
    provider    TEXT        NOT NULL,
    cached_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS food_search_cache_hash_idx ON food_search_cache (query_hash);

-- ─────────────────────────────────────────────────────────────────
-- Trigger: keep updated_at fresh
-- ─────────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER saved_recipes_updated_at
    BEFORE UPDATE ON saved_recipes
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ─────────────────────────────────────────────────────────────────
-- Seed data: a demo user for local testing
-- ─────────────────────────────────────────────────────────────────
INSERT INTO users (email, display_name, api_key)
VALUES ('demo@nutriapi.local', 'Demo User', 'demo-key-change-in-production')
ON CONFLICT (email) DO NOTHING;
