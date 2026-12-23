-- MAIL-03: the mailbox reader's place in the intake mailbox (docs/specs/MAIL-03.md, docs/MAIL_INTAKE.md).
-- Additive and idempotent: two new tables. No existing column or row changes. A fresh build runs this file a second
-- time on top of the schema file, which ends with the same text.
--
-- 1. mail_checkpoints: one row per mailbox: the last message handled, and which worker is reading now. The mailbox is
--    a SHA-256 of its address; the address itself is only in the environment. One mailbox serves every company, so
--    this table has no company.
-- 2. mail_deferred: messages passed over for now: the company is stopped, or handling one failed. Only the number the
--    mail service gave the message is kept; the message stays in the mailbox, unread.

-- The foreign key takes a short lock on tenants. Give up after 5 seconds rather than queue behind a long transaction.
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS mail_checkpoints (
    mailbox         TEXT PRIMARY KEY CHECK (mailbox ~ '^[0-9a-f]{64}$'),
    uid_validity    BIGINT,
    last_uid        BIGINT NOT NULL DEFAULT 0 CHECK (last_uid >= 0),
    claim_token     UUID,
    claimed_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    failed_at       TIMESTAMPTZ,
    last_error_code TEXT CHECK (last_error_code ~ '^[A-Z][A-Z0-9_]{0,99}$'),
    CHECK ((claim_token IS NULL) = (claimed_at IS NULL))
);

CREATE TABLE IF NOT EXISTS mail_deferred (
    mailbox      TEXT NOT NULL REFERENCES mail_checkpoints(mailbox) ON DELETE CASCADE,
    uid          BIGINT NOT NULL CHECK (uid > 0),
    tenant_id    UUID REFERENCES tenants(id) ON DELETE CASCADE,  -- NULL: failed before the company was known
    reason       TEXT NOT NULL CHECK (reason IN ('stopped', 'failed')),
    attempts     INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (mailbox, uid)
);
CREATE INDEX IF NOT EXISTS ix_mail_deferred_company ON mail_deferred (tenant_id);
