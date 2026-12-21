-- MAIL-02: email intake, checks and filing (plan 5.15, 9.2 MAIL-02; docs/specs/MAIL-02.md, docs/MAIL_INTAKE.md).
-- Additive and idempotent: three new tables and one widened CHECK. No existing column or row changes. A fresh build
-- runs this file a second time on top of the schema file, which ends with the same text.
--
-- 1. intake_addresses: one row per company, made when the company's intake is first used: its intake code (the
--    plus-tag of its intake address) and its intake mode, 'staff_only' until a local admin of that company changes
--    it (each change is an intake.set_mode action in the agent log).
-- 2. inbound_messages: one row per message read. A message for no company keeps no content (tenant_id NULL,
--    counted for the platform admin). The body is kept only as shortened plain text.
-- 3. inbound_attachments: one row per attachment, with its outcome. A held attachment keeps its bytes until a person
--    releases or rejects the message; nothing else keeps bytes here (a filed attachment is a document).
-- 4. documents.source_channel also allows 'email'.

-- The foreign keys take a short lock on tenants, users, documents and agent_actions, and the CHECK change takes an
-- ACCESS EXCLUSIVE lock on documents. Give up after 5 seconds rather than queue behind a long transaction and block
-- uploads. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

-- ------------------------------------------------------------------------------------------------ 1. addresses

CREATE TABLE IF NOT EXISTS intake_addresses (
    tenant_id    UUID PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    intake_code  TEXT NOT NULL CONSTRAINT intake_addresses_code_check CHECK (intake_code ~ '^[a-z0-9]{8,32}$'),
    mode         TEXT NOT NULL DEFAULT 'staff_only'
                     CONSTRAINT intake_addresses_mode_check CHECK (mode IN ('staff_only', 'staff_and_known_suppliers')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by   UUID,
    FOREIGN KEY (updated_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (updated_by)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_intake_addresses_code ON intake_addresses (intake_code);

-- ------------------------------------------------------------------------------------------------ 2. messages

CREATE TABLE IF NOT EXISTS inbound_messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID REFERENCES tenants(id) ON DELETE CASCADE,  -- NULL: the address names no company
    source          TEXT NOT NULL CONSTRAINT inbound_messages_source_check CHECK (source IN ('folder', 'mailbox')),
    message_id      TEXT NOT NULL CONSTRAINT inbound_messages_message_id_check
                        CHECK (char_length(message_id) BETWEEN 1 AND 998),
    raw_sha256      TEXT CONSTRAINT inbound_messages_sha_check CHECK (raw_sha256 IS NULL OR raw_sha256 ~ '^[0-9a-f]{64}$'),
    size_bytes      BIGINT NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    from_address    TEXT CHECK (from_address IS NULL OR char_length(from_address) <= 320),
    from_name       TEXT CHECK (from_name IS NULL OR char_length(from_name) <= 200),
    subject         TEXT CHECK (subject IS NULL OR char_length(subject) <= 300),
    body_text       TEXT CHECK (body_text IS NULL OR char_length(body_text) <= 2000),
    sender_checks   TEXT NOT NULL CONSTRAINT inbound_messages_sender_checks_check
                        CHECK (sender_checks IN ('pass', 'fail', 'none')),
    intake_mode     TEXT CONSTRAINT inbound_messages_mode_check
                        CHECK (intake_mode IS NULL OR intake_mode IN ('staff_only', 'staff_and_known_suppliers')),
    sender_kind     TEXT CONSTRAINT inbound_messages_sender_kind_check
                        CHECK (sender_kind IS NULL OR sender_kind IN ('staff', 'supplier', 'other')),
    sender_user_id  UUID,
    outcome         TEXT NOT NULL CONSTRAINT inbound_messages_outcome_check
                        CHECK (outcome IN ('filed', 'held', 'refused', 'duplicate', 'not_processed')),
    reason          TEXT CONSTRAINT inbound_messages_reason_check CHECK (reason IS NULL OR reason ~ '^[a-z][a-z_]{0,39}$'),
    proposal_id     UUID,
    decision        TEXT CONSTRAINT inbound_messages_decision_check
                        CHECK (decision IS NULL OR decision IN ('released', 'rejected')),
    decided_by      UUID,
    decided_at      TIMESTAMPTZ,
    received_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (sender_user_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (sender_user_id),
    FOREIGN KEY (decided_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (decided_by),
    FOREIGN KEY (proposal_id, tenant_id) REFERENCES agent_actions(id, tenant_id) ON DELETE RESTRICT,
    CONSTRAINT inbound_messages_company_check CHECK ((tenant_id IS NULL) = (outcome = 'not_processed')),
    -- A message for no company keeps no content.
    CONSTRAINT inbound_messages_no_content_check CHECK (tenant_id IS NOT NULL OR (from_address IS NULL
        AND from_name IS NULL AND subject IS NULL AND body_text IS NULL)),
    CONSTRAINT inbound_messages_decision_held_check CHECK (decision IS NULL OR outcome = 'held'),
    CONSTRAINT inbound_messages_decided_check CHECK ((decision IS NULL) = (decided_at IS NULL))
);
-- A message id is read once per company. It counts as read once its sender passed the sender checks (5.15 checks
-- the repeat after the sender): a second copy is then recorded as a duplicate, which this index leaves out. A copy
-- held for its sender was not read, so the same message can be held again.
CREATE UNIQUE INDEX IF NOT EXISTS uq_inbound_messages_company_message
    ON inbound_messages (tenant_id, message_id)
    WHERE tenant_id IS NOT NULL AND (outcome IN ('filed', 'refused')
                                     OR (outcome = 'held' AND reason IN ('attachment_cap', 'daily_cap')));
CREATE INDEX IF NOT EXISTS ix_inbound_messages_company_received ON inbound_messages (tenant_id, received_at);
CREATE INDEX IF NOT EXISTS ix_inbound_messages_held ON inbound_messages (tenant_id)
    WHERE outcome = 'held' AND decision IS NULL;

-- ------------------------------------------------------------------------------------------------ 3. attachments

CREATE TABLE IF NOT EXISTS inbound_attachments (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    message_id    UUID NOT NULL,
    position      INTEGER NOT NULL CHECK (position >= 1),
    filename      TEXT NOT NULL CHECK (char_length(filename) BETWEEN 1 AND 255),
    content_type  TEXT NOT NULL CHECK (char_length(content_type) BETWEEN 1 AND 255),
    size_bytes    BIGINT NOT NULL CHECK (size_bytes >= 0),
    sha256        TEXT CONSTRAINT inbound_attachments_sha_check CHECK (sha256 IS NULL OR sha256 ~ '^[0-9a-f]{64}$'),
    outcome       TEXT NOT NULL CONSTRAINT inbound_attachments_outcome_check
                      CHECK (outcome IN ('filed', 'held', 'refused', 'duplicate', 'skipped')),
    reason        TEXT CONSTRAINT inbound_attachments_reason_check CHECK (reason IS NULL OR reason ~ '^[a-z][a-z_]{0,39}$'),
    -- What the attachment checks alone found, apart from a hold: what a release does with it.
    file_check    TEXT NOT NULL CONSTRAINT inbound_attachments_file_check_check
                      CHECK (file_check IN ('document', 'layout_image', 'not_a_document', 'too_large')),
    document_id   UUID,
    content       BYTEA,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (message_id, position),
    FOREIGN KEY (message_id, tenant_id) REFERENCES inbound_messages(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE SET NULL (document_id),
    -- Only a held attachment keeps its bytes.
    CONSTRAINT inbound_attachments_content_check CHECK (content IS NULL OR outcome = 'held')
);
CREATE INDEX IF NOT EXISTS ix_inbound_attachments_company ON inbound_attachments (tenant_id, outcome, created_at);

-- ------------------------------------------------------------------------------------------------ 4. source channel

-- The CHECK was declared inline, and Postgres named it documents_source_channel_check. Drop every CHECK on that one
-- column whatever its name, so an older database cannot keep a second rule that refuses 'email'. The new rule allows
-- more than the old one, so every existing row already meets it: NOT VALID skips the scan of documents, and the
-- ACCESS EXCLUSIVE lock is held only for the catalogue change. New and changed rows are checked as usual.
DO $$
DECLARE
    rule RECORD;
BEGIN
    FOR rule IN
        SELECT c.conname FROM pg_constraint c
        JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attname = 'source_channel'
        WHERE c.conrelid = 'documents'::regclass AND c.contype = 'c' AND c.conkey = ARRAY[a.attnum]
    LOOP
        EXECUTE format('ALTER TABLE documents DROP CONSTRAINT %I', rule.conname);
    END LOOP;
END $$;
ALTER TABLE documents ADD CONSTRAINT documents_source_channel_check
    CHECK (source_channel IN ('upload', 'camera', 'email')) NOT VALID;
