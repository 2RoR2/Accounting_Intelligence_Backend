-- FIXES-18E: the bank account of each approved bill (docs/specs/FIXES-18E.md).
-- Additive and idempotent: one new append-only table. No existing column, row or function changes. A fresh build runs
-- this file a second time on top of the schema file, which ends with the same text.
--
-- payee_accounts: one row per approval of a supplier document, written in the approval's own transaction: the printed
-- bank account as a one-way key (of the company, the supplier and the number) and its last four digits, never the
-- number itself, and how it was read. 'none' means that no account was found. The newest row of a document counts, and
-- only while the document is approved. recorded_by is NULL for a row the fill-in or a demo seed wrote.
--
-- Rows are never changed or removed: agent_log_append_only() refuses UPDATE, DELETE and TRUNCATE.

-- The foreign keys take short locks on tenants, documents and users. Give up after 5 seconds rather than queue behind a
-- long transaction. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS payee_accounts (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq               BIGINT GENERATED ALWAYS AS IDENTITY,
    tenant_id         UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    document_id       UUID NOT NULL,
    content_revision  INTEGER NOT NULL CHECK (content_revision >= 1),
    supplier_key      TEXT NOT NULL,   -- the supplier's name as Fraud Shield compares it
    account_key       TEXT CONSTRAINT payee_accounts_account_key_check CHECK (account_key ~ '^[0-9a-f]{64}$'),
    account_last4     TEXT CONSTRAINT payee_accounts_last4_check CHECK (account_last4 ~ '^[0-9]{4}$'),
    source            TEXT NOT NULL CONSTRAINT payee_accounts_source_check
                          CHECK (source IN ('field', 'ocr', 'person', 'none')),
    recorded_by       UUID,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT payee_accounts_account_or_none
        CHECK ((source = 'none') = (account_key IS NULL) AND (source = 'none') = (account_last4 IS NULL)),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (recorded_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS ix_payee_accounts_document ON payee_accounts (tenant_id, document_id, seq);

DROP TRIGGER IF EXISTS payee_accounts_append_only_row ON payee_accounts;
CREATE TRIGGER payee_accounts_append_only_row BEFORE UPDATE OR DELETE ON payee_accounts
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS payee_accounts_append_only_truncate ON payee_accounts;
CREATE TRIGGER payee_accounts_append_only_truncate BEFORE TRUNCATE ON payee_accounts
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();
