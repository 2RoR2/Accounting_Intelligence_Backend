-- AG-03: agent identities, the agent tables of plan 5.6 and the hash-chained agent log (docs/specs/AG-03.md).
-- Idempotent; the same text is appended to the consolidated schema file, so a fresh build and an upgraded
-- database end the same. A fresh build runs this file a second time on top of the schema file.
--
-- 1. users gains the 'agent' role and an agent_key. An agent row belongs to a company, has no password hash and
--    no authenticator, and there is one per company and key.
-- 2. Eight tables: autonomy_policies, agent_lane_state, agent_runs, agent_actions, agent_action_events,
--    agent_review_batches, agent_supplier_levels, agent_jobs. Every row carries its company (tenant_id), except the
--    one platform row of autonomy_policies.
-- 3. agent_actions and agent_action_events are append-only (AGENT_LOG_APPEND_ONLY, as AG-01 for audit_logs) and
--    each keeps one hash chain per company: seq, prev_hash and row_hash. services/agents/ledger.py computes the
--    hash; the chain guard refuses a row that does not follow the company's last row (AGENT_LOG_CHAIN_BROKEN).
-- 4. autonomy_policies is append-only too: a change is a new version. The platform row holds the platform
--    ceilings of plan 4.7.
--
-- As with AG-01, the table owner can still disable a trigger; that is a database-permissions question.

-- The ALTER TABLEs on users take an ACCESS EXCLUSIVE lock. Give up after 5 seconds rather than queue
-- behind a long transaction and block every sign-in. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

-- ------------------------------------------------------------------------------------------------ 1. agent users

ALTER TABLE users ADD COLUMN IF NOT EXISTS agent_key TEXT;

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('super_admin', 'local_admin', 'accountant', 'agent'));

-- The role-to-company rule was declared without a name, and Postgres called it users_check. Drop it only by that
-- name and only while it is that rule, then add it back with a name and with 'agent'.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint
               WHERE conrelid = 'users'::regclass AND conname = 'users_check'
                 AND pg_get_constraintdef(oid) LIKE '%super_admin%'
                 AND pg_get_constraintdef(oid) LIKE '%tenant_id IS NULL%') THEN
        ALTER TABLE users DROP CONSTRAINT users_check;
    END IF;
END $$;
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_tenant_check;
ALTER TABLE users ADD CONSTRAINT users_role_tenant_check CHECK (
    (role = 'super_admin' AND tenant_id IS NULL)
    OR (role IN ('local_admin', 'accountant', 'agent') AND tenant_id IS NOT NULL));

-- An agent cannot sign in: no password hash and no authenticator, whatever code path writes the row.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_agent_identity_check;
ALTER TABLE users ADD CONSTRAINT users_agent_identity_check CHECK (
    (role = 'agent') = (agent_key IS NOT NULL)
    AND (role <> 'agent' OR (password_hash IS NULL AND totp_secret_enc IS NULL AND NOT totp_enabled
                             AND agent_key ~ '^[a-z][a-z_]{0,31}$')));
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_agent_key ON users (tenant_id, agent_key) WHERE agent_key IS NOT NULL;

-- ------------------------------------------------------------------------------------------------ guards

CREATE OR REPLACE FUNCTION agent_log_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'AGENT_LOG_APPEND_ONLY: % rows cannot be changed or removed (%)', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              HINT = 'Append instead: an agent_action_events row for what happened, or a new autonomy_policies version.';
END;
$$;

-- Each company has one chain per log table. The row must follow the company's last row: seq is one more, and
-- prev_hash is that row's row_hash (64 zeros for the first). The lock is the one services/agents/ledger.py takes
-- before it reads the last row, so two writers queue instead of forking the chain.
CREATE OR REPLACE FUNCTION agent_log_chain_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    last_seq BIGINT;
    last_hash TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('agent_log:' || NEW.tenant_id::text, 0));
    EXECUTE format('SELECT seq, row_hash FROM %I.%I WHERE tenant_id = $1 ORDER BY seq DESC LIMIT 1',
                   TG_TABLE_SCHEMA, TG_TABLE_NAME)
        INTO last_seq, last_hash USING NEW.tenant_id;
    IF NEW.seq IS DISTINCT FROM COALESCE(last_seq, 0) + 1
       OR NEW.prev_hash IS DISTINCT FROM COALESCE(last_hash, repeat('0', 64)) THEN
        RAISE EXCEPTION 'AGENT_LOG_CHAIN_BROKEN: a % row must follow row % of its company''s chain',
                        TG_TABLE_NAME, COALESCE(last_seq, 0)
            USING ERRCODE = 'check_violation', HINT = 'Append through services/agents/ledger.py.';
    END IF;
    RETURN NEW;
END;
$$;

-- ------------------------------------------------------------------------------------------------ 2. tables

-- Versioned autonomy settings. tenant_id NULL is the platform row (the ceilings only the platform admin edits).
-- The active version is the highest one whose effective_from has passed. created_at is when it was saved.
CREATE TABLE IF NOT EXISTS autonomy_policies (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID REFERENCES tenants(id) ON DELETE RESTRICT,
    version        INTEGER NOT NULL CHECK (version >= 1),
    lanes          JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(lanes) = 'object'),
    settings       JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(settings) = 'object'),
    note           TEXT CHECK (note IS NULL OR char_length(note) <= 2000),
    created_by     UUID REFERENCES users(id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    effective_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (effective_from >= created_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_autonomy_policies_company_version
    ON autonomy_policies (tenant_id, version) WHERE tenant_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_autonomy_policies_platform_version
    ON autonomy_policies (version) WHERE tenant_id IS NULL;

-- Per company and lane: paused, or on full review for its next N items. lane '*' is the company's stop switch.
CREATE TABLE IF NOT EXISTS agent_lane_state (
    tenant_id             UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lane                  TEXT NOT NULL CHECK (lane = '*' OR lane ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$'),
    paused                BOOLEAN NOT NULL DEFAULT FALSE,
    paused_reason         TEXT CHECK (paused_reason IS NULL OR char_length(paused_reason) <= 2000),
    paused_by             UUID,
    paused_at             TIMESTAMPTZ,
    full_review_remaining INTEGER NOT NULL DEFAULT 0 CHECK (full_review_remaining >= 0),
    full_review_reason    TEXT CHECK (full_review_reason IS NULL OR char_length(full_review_reason) <= 2000),
    updated_by            UUID,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, lane),
    FOREIGN KEY (paused_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (paused_by),
    FOREIGN KEY (updated_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (updated_by),
    CHECK (NOT paused OR (paused_reason IS NOT NULL AND paused_at IS NOT NULL))
);

-- Queued and scheduled agent work (AG-08). pending_jobs, the extraction queue, is left alone.
CREATE TABLE IF NOT EXISTS agent_jobs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_key       TEXT NOT NULL CHECK (agent_key ~ '^[a-z][a-z_]{0,31}$'),
    job_type        TEXT NOT NULL CHECK (char_length(job_type) BETWEEN 1 AND 100),
    subject_type    TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id      TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(payload) = 'object'),
    status          TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    run_after       TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts        INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts    INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    claim_token     UUID,
    claimed_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    last_error_code TEXT CHECK (last_error_code IS NULL OR char_length(last_error_code) <= 100),
    dedupe_key      TEXT CHECK (dedupe_key IS NULL OR char_length(dedupe_key) BETWEEN 1 AND 200),
    created_by      UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (created_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (created_by),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_jobs_due ON agent_jobs (run_after) WHERE status = 'queued';
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_jobs_open_dedupe
    ON agent_jobs (tenant_id, dedupe_key) WHERE dedupe_key IS NOT NULL AND status IN ('queued', 'running');

-- One row per agent run: which agent, why it ran, on what, in which mode, with which model and how many tokens.
CREATE TABLE IF NOT EXISTS agent_runs (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_key          TEXT NOT NULL CHECK (agent_key ~ '^[a-z][a-z_]{0,31}$'),
    agent_user_id      UUID NOT NULL,
    job_id             UUID,
    trigger_kind       TEXT NOT NULL CHECK (char_length(trigger_kind) BETWEEN 1 AND 100),
    subject_type       TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id         TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    mode               TEXT NOT NULL CHECK (mode IN ('shadow', 'live')),
    model              TEXT,
    provider           TEXT,
    prompt_fingerprint TEXT,
    input_tokens       INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens      INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    status             TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'succeeded', 'failed', 'cancelled')),
    error_code         TEXT CHECK (error_code IS NULL OR char_length(error_code) <= 100),
    started_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at        TIMESTAMPTZ,
    UNIQUE (id, tenant_id),
    FOREIGN KEY (agent_user_id, tenant_id) REFERENCES users(id, tenant_id),
    FOREIGN KEY (job_id, tenant_id) REFERENCES agent_jobs(id, tenant_id) ON DELETE SET NULL (job_id),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL)),
    CHECK ((status = 'running') = (finished_at IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_runs_company_started ON agent_runs (tenant_id, started_at DESC);

-- One row per proposed action. Append-only and hash-chained per company.
CREATE TABLE IF NOT EXISTS agent_actions (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    seq            BIGINT NOT NULL CHECK (seq >= 1),
    prev_hash      TEXT NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    row_hash       TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
    run_id         UUID,
    actor_id       UUID,
    actor_role     TEXT NOT NULL CHECK (actor_role IN ('local_admin', 'accountant', 'agent', 'system')),
    actor_name     TEXT NOT NULL CHECK (char_length(actor_name) BETWEEN 1 AND 200),
    agent_key      TEXT CHECK (agent_key IS NULL OR agent_key ~ '^[a-z][a-z_]{0,31}$'),
    action         TEXT NOT NULL CHECK (action ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    effect_class   TEXT NOT NULL CHECK (effect_class IN ('read', 'draft', 'status', 'ledger', 'external', 'config')),
    mode           TEXT NOT NULL CHECK (mode IN ('shadow', 'live')),
    subject_type   TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id     TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    arguments      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(arguments) = 'object'),
    proposal       JSONB,
    evidence       JSONB NOT NULL DEFAULT '{}'::jsonb,
    tier           TEXT NOT NULL CHECK (tier IN ('tier1', 'tier2', 'tier3', 'never')),
    lane           TEXT CHECK (lane IS NULL OR lane ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$'),
    lane_owner_id  UUID,
    reasons        JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(reasons) = 'array'),
    policy_id      UUID REFERENCES autonomy_policies(id) ON DELETE RESTRICT,
    policy_version INTEGER CHECK (policy_version IS NULL OR policy_version >= 1),
    plan_hash      TEXT CHECK (plan_hash IS NULL OR char_length(plan_hash) BETWEEN 1 AND 128),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, seq),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (run_id, tenant_id) REFERENCES agent_runs(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (actor_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (lane_owner_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    CHECK ((actor_role = 'system') = (actor_id IS NULL)),
    CHECK ((actor_role = 'agent') = (agent_key IS NOT NULL)),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL)),
    CHECK ((policy_id IS NULL) = (policy_version IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_actions_subject ON agent_actions (tenant_id, subject_type, subject_id);
CREATE INDEX IF NOT EXISTS ix_agent_actions_company_created ON agent_actions (tenant_id, created_at);

-- What happened to an action. Append-only and hash-chained per company.
CREATE TABLE IF NOT EXISTS agent_action_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    seq         BIGINT NOT NULL CHECK (seq >= 1),
    prev_hash   TEXT NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    row_hash    TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
    action_id   UUID NOT NULL,
    event_type  TEXT NOT NULL CHECK (event_type IN ('approved', 'rejected', 'executed', 'sent', 'failed', 'sampled',
                                                   'reviewed', 'flagged', 'undone', 'expired', 'outcome_recorded')),
    actor_id    UUID,
    actor_role  TEXT NOT NULL CHECK (actor_role IN ('local_admin', 'accountant', 'agent', 'system')),
    actor_name  TEXT NOT NULL CHECK (char_length(actor_name) BETWEEN 1 AND 200),
    reason      TEXT CHECK (reason IS NULL OR char_length(reason) <= 2000),
    detail      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, seq),
    FOREIGN KEY (action_id, tenant_id) REFERENCES agent_actions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (actor_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    CHECK ((actor_role = 'system') = (actor_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_action_events_action ON agent_action_events (tenant_id, action_id);
-- An action is executed at most once, even when the runner retries after a crash (AG-04).
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_action_events_executed
    ON agent_action_events (action_id) WHERE event_type = 'executed';

-- The daily batch of tier 2 actions: who reviews it, what was selected and why, and the seed of the random draw.
CREATE TABLE IF NOT EXISTS agent_review_batches (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    batch_date  DATE NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    reviewer_id UUID,
    counts      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(counts) = 'object'),
    selection   JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(selection) = 'array'),
    draw_seed   TEXT CHECK (draw_seed IS NULL OR char_length(draw_seed) <= 200),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at   TIMESTAMPTZ,
    closed_by   UUID,
    UNIQUE (tenant_id, batch_date),
    FOREIGN KEY (reviewer_id, tenant_id) REFERENCES users(id, tenant_id),
    FOREIGN KEY (closed_by, tenant_id) REFERENCES users(id, tenant_id),
    CHECK ((status = 'closed') = (closed_at IS NOT NULL)),
    CHECK (status = 'open' OR closed_by IS NOT NULL)
);

-- The current level per supplier and action, with the reason and the date (AG-16).
CREATE TABLE IF NOT EXISTS agent_supplier_levels (
    tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_id  UUID NOT NULL,
    action     TEXT NOT NULL CHECK (action ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    level      INTEGER NOT NULL DEFAULT 0 CHECK (level >= 0),
    reason     TEXT NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 2000),
    changed_by UUID,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, vendor_id, action),
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (changed_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (changed_by)
);

-- ------------------------------------------------------------------------------------------------ 3. triggers

DROP TRIGGER IF EXISTS agent_actions_chain_guard ON agent_actions;
CREATE TRIGGER agent_actions_chain_guard BEFORE INSERT ON agent_actions
    FOR EACH ROW EXECUTE FUNCTION agent_log_chain_guard();
DROP TRIGGER IF EXISTS agent_actions_append_only_row ON agent_actions;
CREATE TRIGGER agent_actions_append_only_row BEFORE UPDATE OR DELETE ON agent_actions
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS agent_actions_append_only_truncate ON agent_actions;
CREATE TRIGGER agent_actions_append_only_truncate BEFORE TRUNCATE ON agent_actions
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

DROP TRIGGER IF EXISTS agent_action_events_chain_guard ON agent_action_events;
CREATE TRIGGER agent_action_events_chain_guard BEFORE INSERT ON agent_action_events
    FOR EACH ROW EXECUTE FUNCTION agent_log_chain_guard();
DROP TRIGGER IF EXISTS agent_action_events_append_only_row ON agent_action_events;
CREATE TRIGGER agent_action_events_append_only_row BEFORE UPDATE OR DELETE ON agent_action_events
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS agent_action_events_append_only_truncate ON agent_action_events;
CREATE TRIGGER agent_action_events_append_only_truncate BEFORE TRUNCATE ON agent_action_events
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

DROP TRIGGER IF EXISTS autonomy_policies_append_only_row ON autonomy_policies;
CREATE TRIGGER autonomy_policies_append_only_row BEFORE UPDATE OR DELETE ON autonomy_policies
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS autonomy_policies_append_only_truncate ON autonomy_policies;
CREATE TRIGGER autonomy_policies_append_only_truncate BEFORE TRUNCATE ON autonomy_policies
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

-- ------------------------------------------------------------------------------------------------ 4. platform row

-- The platform ceilings of plan 4.7: the amount ceiling, the small-items ceiling and the lowest sample rate
-- (1 in 10). Money is a decimal string, never a float. Inserted once.
INSERT INTO autonomy_policies (tenant_id, version, settings, note)
SELECT NULL, 1,
       '{"amountCeiling": "5000.00", "smallItemsCeiling": "300.00", "sampleFloorOneIn": 10}'::jsonb,
       'Platform ceilings: the defaults of plan 4.7 (AG-03).'
WHERE NOT EXISTS (SELECT 1 FROM autonomy_policies WHERE tenant_id IS NULL);
