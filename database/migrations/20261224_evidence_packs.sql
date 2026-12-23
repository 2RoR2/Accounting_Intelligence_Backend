-- EVD-01: evidence packs (plan 9.10 EVD-01; docs/specs/EVD-01.md).
-- Additive and idempotent: one new append-only table, and one more event type in the agent log's rule. No existing
-- row changes. A fresh build runs this file a second time on top of the schema file, which ends with the same text.
--
-- 1. agent_action_events may hold 'pack_built': the hashes of a pack's input snapshot, workbook and PDF.
-- 2. evidence_packs: the two files of each pack and what they were built from. A rebuild is a new row with the next
--    version; UPDATE, DELETE and TRUNCATE are refused (AGENT_LOG_APPEND_ONLY). The database itself checks that a
--    file's SHA-256 is the one stored beside it.

-- The rule and the foreign keys take short locks. Give up after 5 seconds rather than queue behind a long
-- transaction. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'agent_action_events'::regclass
                   AND conname = 'agent_action_events_event_type_check'
                   AND pg_get_constraintdef(oid) LIKE '%pack_built%') THEN
        ALTER TABLE agent_action_events DROP CONSTRAINT IF EXISTS agent_action_events_event_type_check;
        ALTER TABLE agent_action_events ADD CONSTRAINT agent_action_events_event_type_check
            CHECK (event_type IN ('approved', 'rejected', 'executed', 'sent', 'failed', 'sampled', 'reviewed',
                                  'flagged', 'undone', 'expired', 'outcome_recorded', 'pack_built'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS evidence_packs (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    template          TEXT NOT NULL CHECK (template ~ '^[a-z][a-z_]{0,59}$'),
    bank_account_ref  TEXT NOT NULL CHECK (btrim(bank_account_ref) <> ''),
    ledger_account_id UUID NOT NULL,   -- no foreign key: the pack outlives a removed account
    period_start      DATE,            -- NULL: no reconciliation period was entered
    period_end        DATE NOT NULL,
    version           INTEGER NOT NULL CHECK (version >= 1),
    input_sha256      TEXT NOT NULL CHECK (input_sha256 ~ '^[0-9a-f]{64}$'),
    workbook_sha256   TEXT NOT NULL,
    pdf_sha256        TEXT NOT NULL,
    workbook          BYTEA NOT NULL,
    pdf               BYTEA NOT NULL,
    document_ids      UUID[] NOT NULL DEFAULT '{}',  -- the documents whose contents are in the workbook
    review_status     TEXT NOT NULL CHECK (review_status IN ('pending', 'reviewed')),
    reviewer_name     TEXT,
    reviewed_on       DATE,
    agent_key         TEXT CHECK (agent_key IS NULL OR agent_key ~ '^[a-z][a-z_]{0,31}$'),
    action_id         UUID NOT NULL,   -- the agent's action, or the entry of the person's request
    built_by          UUID NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, template, bank_account_ref, ledger_account_id, period_end, version),
    FOREIGN KEY (action_id, tenant_id) REFERENCES agent_actions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (built_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    CONSTRAINT evidence_packs_workbook_check CHECK (octet_length(workbook) BETWEEN 1 AND 20971520
        AND encode(sha256(workbook), 'hex') = workbook_sha256),
    CONSTRAINT evidence_packs_pdf_check CHECK (octet_length(pdf) BETWEEN 1 AND 2097152
        AND encode(sha256(pdf), 'hex') = pdf_sha256),
    CHECK ((review_status = 'reviewed') = (reviewer_name IS NOT NULL AND reviewed_on IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_evidence_packs_company ON evidence_packs (tenant_id, created_at DESC);

DROP TRIGGER IF EXISTS evidence_packs_append_only_row ON evidence_packs;
CREATE TRIGGER evidence_packs_append_only_row BEFORE UPDATE OR DELETE ON evidence_packs
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS evidence_packs_append_only_truncate ON evidence_packs;
CREATE TRIGGER evidence_packs_append_only_truncate BEFORE TRUNCATE ON evidence_packs
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();
