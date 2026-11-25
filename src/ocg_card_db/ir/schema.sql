-- Effect IR tables (specs/002-effect-ir/data-model.md section 3).
-- Idempotent; applied after the 001 schema. card_effect_irs holds the canonical document;
-- the ir_* tables are projections rebuilt from it in the same transaction.

CREATE TABLE IF NOT EXISTS card_effect_irs (
    cid               integer PRIMARY KEY REFERENCES cards (cid) ON DELETE CASCADE,
    ir                jsonb,
    ir_version        smallint NOT NULL,
    extractor_version text NOT NULL,
    source_hash       char(64) NOT NULL,
    status            text NOT NULL,
    review_reasons    jsonb NOT NULL DEFAULT '[]'::jsonb,
    error             text,
    model             text,
    extracted_at      timestamptz NOT NULL DEFAULT now(),
    reviewed_at       timestamptz,
    CONSTRAINT card_effect_irs_status
        CHECK (status IN ('extracted', 'needs_review', 'failed', 'reviewed')),
    CONSTRAINT card_effect_irs_ir_unless_failed
        CHECK ((status = 'failed') = (ir IS NULL))
);
CREATE INDEX IF NOT EXISTS card_effect_irs_status_idx ON card_effect_irs (status);

CREATE TABLE IF NOT EXISTS ir_event_types (
    name   text NOT NULL,
    parent text,
    UNIQUE NULLS NOT DISTINCT (name, parent)
);

CREATE TABLE IF NOT EXISTS ir_effects (
    cid             integer NOT NULL REFERENCES card_effect_irs (cid) ON DELETE CASCADE,
    label           text NOT NULL,
    kind            text NOT NULL,
    zones           text[] NOT NULL DEFAULT '{}',
    frequency_scopes text[] NOT NULL DEFAULT '{}',
    span_source     text,
    span_start      integer,
    span_end        integer,
    PRIMARY KEY (cid, label)
);
-- IR v2: an effect can have several frequency limits (frequency_scope -> frequency_scopes).
-- Granted effects (Grant.effects) are rows too, with labels such as "1.1".
ALTER TABLE ir_effects ADD COLUMN IF NOT EXISTS frequency_scopes text[] NOT NULL DEFAULT '{}';
ALTER TABLE ir_effects DROP COLUMN IF EXISTS frequency_scope;

CREATE TABLE IF NOT EXISTS ir_effect_events (
    cid       integer NOT NULL,
    label     text NOT NULL,
    seq       smallint NOT NULL,
    event     text NOT NULL,
    subject   jsonb NOT NULL,
    from_zone text,
    to_zone   text,
    cause     text,
    PRIMARY KEY (cid, label, seq),
    FOREIGN KEY (cid, label) REFERENCES ir_effects (cid, label) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ir_effect_events_event_idx ON ir_effect_events (event);

CREATE TABLE IF NOT EXISTS ir_actions (
    cid        integer NOT NULL,
    label      text NOT NULL,
    seq        smallint NOT NULL,
    role       text NOT NULL,
    verb       text NOT NULL,
    from_zones text[] NOT NULL DEFAULT '{}',
    to_zone    text,
    controller text NOT NULL,
    object     jsonb NOT NULL,
    targets    boolean NOT NULL,
    optional   boolean NOT NULL,
    PRIMARY KEY (cid, label, seq),
    FOREIGN KEY (cid, label) REFERENCES ir_effects (cid, label) ON DELETE CASCADE,
    CONSTRAINT ir_actions_role CHECK (role IN ('cost', 'action', 'choice'))
);
CREATE INDEX IF NOT EXISTS ir_actions_verb_idx ON ir_actions (verb);

CREATE TABLE IF NOT EXISTS ir_restrictions (
    cid        integer NOT NULL,
    label      text NOT NULL,
    seq        smallint NOT NULL,
    who        text NOT NULL,
    kind       text NOT NULL,
    action     text NOT NULL,
    filter     jsonb,
    from_zones text[] NOT NULL DEFAULT '{}',
    duration   text NOT NULL,
    PRIMARY KEY (cid, label, seq),
    FOREIGN KEY (cid, label) REFERENCES ir_effects (cid, label) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS ir_summon_materials (
    cid    integer PRIMARY KEY REFERENCES card_effect_irs (cid) ON DELETE CASCADE,
    method text NOT NULL,
    min    smallint,
    max    smallint,
    spec   jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS ir_card_archetypes (
    cid       integer NOT NULL REFERENCES card_effect_irs (cid) ON DELETE CASCADE,
    archetype text NOT NULL,
    relation  text NOT NULL,
    PRIMARY KEY (cid, archetype, relation),
    CONSTRAINT ir_card_archetypes_relation
        CHECK (relation IN ('name_contains', 'treated_as', 'text_reference'))
);
CREATE INDEX IF NOT EXISTS ir_card_archetypes_archetype_idx ON ir_card_archetypes (archetype);

CREATE TABLE IF NOT EXISTS ir_name_aliases (
    cid   integer NOT NULL REFERENCES card_effect_irs (cid) ON DELETE CASCADE,
    alias text NOT NULL,
    zones text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (cid, alias)
);

CREATE TABLE IF NOT EXISTS ir_eval_runs (
    id                serial PRIMARY KEY,
    run_at            timestamptz NOT NULL DEFAULT now(),
    extractor_version text NOT NULL,
    model             text,
    metrics           jsonb NOT NULL,
    mismatches        jsonb NOT NULL,
    cases             jsonb NOT NULL DEFAULT '[]'::jsonb
);

CREATE TABLE IF NOT EXISTS ir_extraction_calls (
    id                serial PRIMARY KEY,
    run_id            text NOT NULL,
    started_at        timestamptz NOT NULL DEFAULT now(),
    duration_ms       integer,
    model             text NOT NULL,
    cids              integer[] NOT NULL,
    outcome           text NOT NULL,
    input_tokens      integer,
    output_tokens     integer,
    cache_read_tokens integer,
    cost_usd_equiv    numeric(10, 4),
    error             text,
    CONSTRAINT ir_extraction_calls_outcome CHECK (outcome IN (
        'success', 'schema_error', 'cid_mismatch', 'rate_limited', 'overloaded', 'error'))
);
CREATE INDEX IF NOT EXISTS ir_extraction_calls_model_idx ON ir_extraction_calls (model, started_at);

-- Phase 9 (research R15): expression types per card, for re-extracting only affected cards.
CREATE TABLE IF NOT EXISTS ir_card_patterns (
    cid             integer NOT NULL REFERENCES cards (cid) ON DELETE CASCADE,
    pattern         text NOT NULL,
    count           integer NOT NULL,
    catalog_version smallint NOT NULL,
    PRIMARY KEY (cid, pattern)
);
CREATE INDEX IF NOT EXISTS ir_card_patterns_pattern_idx ON ir_card_patterns (pattern);

-- Phase 9: budgeted extraction runs and their rounds.
CREATE TABLE IF NOT EXISTS ir_extraction_runs (
    run_id      text PRIMARY KEY,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    budget      numeric(10, 2),
    stop_reason text,
    rounds      jsonb NOT NULL DEFAULT '[]'::jsonb
);
