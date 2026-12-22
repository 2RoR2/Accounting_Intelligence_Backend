-- SEC-06: the bank-detail change hold (plan 9.3 SEC-06, 12.1, 12.4; docs/specs/SEC-06.md).
-- Additive and idempotent: three new append-only tables, their guards, and one AFTER trigger on vendors and on
-- supplier_contacts. No existing column, row or function changes. A fresh build runs this file a second time on top
-- of the schema file, which ends with the same text.
--
-- 1. supplier_phone_log: every phone number a supplier has had on file, and since when. The two triggers write it, so
--    "the supplier's contact details as they stood before the document arrived" can be read later, whatever has been
--    edited since. A row with phone NULL says the number was removed.
-- 2. payee_call_backs: one row per call to a supplier about a changed bank account: who called, the number used (a
--    supplier_phone_log row, never typed text), when, who answered and the result. It names the account by a
--    one-way key, so a call about one account never lifts the hold for another.
-- 3. payee_hold_switches: a company's switch for the hold. No row means the hold is on; the newest row decides.
--
-- Rows are never changed or removed: the AG-03 guard agent_log_append_only() refuses UPDATE, DELETE and TRUNCATE
-- (AGENT_LOG_APPEND_ONLY).

-- The triggers and foreign keys take short locks on vendors, supplier_contacts, documents, users and tenants. Give up
-- after 5 seconds rather than queue behind a long transaction. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

-- ------------------------------------------------------------------------------------------------ 1. phone log

CREATE TABLE IF NOT EXISTS supplier_phone_log (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq           BIGINT GENERATED ALWAYS AS IDENTITY,
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    vendor_id     UUID NOT NULL,   -- no foreign key: the log outlives the supplier row
    source        TEXT NOT NULL CONSTRAINT supplier_phone_log_source_check CHECK (source IN ('supplier', 'contact')),
    source_id     UUID NOT NULL,   -- the vendors or supplier_contacts row the number was read from
    contact_name  TEXT NOT NULL,
    phone         TEXT,
    valid_from    TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, tenant_id)
);
CREATE INDEX IF NOT EXISTS ix_supplier_phone_log_vendor ON supplier_phone_log (tenant_id, vendor_id, source_id, seq);
CREATE INDEX IF NOT EXISTS ix_supplier_phone_log_source ON supplier_phone_log (source_id);

CREATE OR REPLACE FUNCTION supplier_phone_log_write() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    number TEXT := NULLIF(btrim(NEW.phone), '');
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF number IS NULL THEN RETURN NULL; END IF;
    ELSIF number IS NOT DISTINCT FROM NULLIF(btrim(OLD.phone), '') THEN
        RETURN NULL;
    END IF;
    IF TG_TABLE_NAME = 'vendors' THEN
        INSERT INTO supplier_phone_log(tenant_id, vendor_id, source, source_id, contact_name, phone)
        VALUES (NEW.tenant_id, NEW.id, 'supplier', NEW.id, NEW.vendor_name, number);
    ELSE
        INSERT INTO supplier_phone_log(tenant_id, vendor_id, source, source_id, contact_name, phone)
        VALUES (NEW.tenant_id, NEW.vendor_id, 'contact', NEW.id, NEW.contact_name, number);
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS vendors_phone_log ON vendors;
CREATE TRIGGER vendors_phone_log AFTER INSERT OR UPDATE OF phone ON vendors
    FOR EACH ROW EXECUTE FUNCTION supplier_phone_log_write();
DROP TRIGGER IF EXISTS supplier_contacts_phone_log ON supplier_contacts;
CREATE TRIGGER supplier_contacts_phone_log AFTER INSERT OR UPDATE OF phone ON supplier_contacts
    FOR EACH ROW EXECUTE FUNCTION supplier_phone_log_write();

-- The numbers on file today. updated_at is the latest moment each could have been entered, so a number is never
-- taken to be older than it may be.
INSERT INTO supplier_phone_log(tenant_id, vendor_id, source, source_id, contact_name, phone, valid_from)
SELECT v.tenant_id, v.id, 'supplier', v.id, v.vendor_name, btrim(v.phone), GREATEST(v.updated_at, v.created_at)
FROM vendors v
WHERE NULLIF(btrim(v.phone), '') IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM supplier_phone_log l WHERE l.source_id = v.id);
INSERT INTO supplier_phone_log(tenant_id, vendor_id, source, source_id, contact_name, phone, valid_from)
SELECT c.tenant_id, c.vendor_id, 'contact', c.id, c.contact_name, btrim(c.phone), GREATEST(c.updated_at, c.created_at)
FROM supplier_contacts c
WHERE NULLIF(btrim(c.phone), '') IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM supplier_phone_log l WHERE l.source_id = c.id);

-- ------------------------------------------------------------------------------------------------ 2. call-backs

CREATE TABLE IF NOT EXISTS payee_call_backs (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq                   BIGINT GENERATED ALWAYS AS IDENTITY,
    tenant_id             UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    document_id           UUID NOT NULL,
    content_revision      INTEGER NOT NULL CHECK (content_revision >= 1),
    account_key           TEXT NOT NULL CONSTRAINT payee_call_backs_account_key_check CHECK (account_key ~ '^[0-9a-f]{64}$'),
    account_last4         TEXT NOT NULL CONSTRAINT payee_call_backs_last4_check CHECK (account_last4 ~ '^[0-9]{4}$'),
    supplier_name         TEXT NOT NULL,
    document_received_at  TIMESTAMPTZ NOT NULL,
    called_by             UUID NOT NULL,
    number_id             UUID NOT NULL,
    number_used           TEXT NOT NULL,   -- copied from supplier_phone_log by the guard below
    called_at             TIMESTAMPTZ NOT NULL,
    answered_by           TEXT CONSTRAINT payee_call_backs_answered_by_check
                              CHECK (answered_by IS NULL OR char_length(btrim(answered_by)) BETWEEN 1 AND 200),
    result                TEXT NOT NULL CONSTRAINT payee_call_backs_result_check
                              CHECK (result IN ('confirmed', 'not_confirmed', 'no_answer')),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT payee_call_backs_someone_answered CHECK ((result = 'no_answer') = (answered_by IS NULL)),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (called_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (number_id, tenant_id) REFERENCES supplier_phone_log(id, tenant_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS ix_payee_call_backs_document ON payee_call_backs (tenant_id, document_id, seq);

CREATE OR REPLACE FUNCTION payee_call_backs_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    listed supplier_phone_log%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.called_by AND tenant_id = NEW.tenant_id
                   AND role IN ('accountant', 'local_admin') AND status = 'active') THEN
        RAISE EXCEPTION 'PAYEE_CALL_BACK_CALLER: only a person of the company records a call-back'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT * INTO listed FROM supplier_phone_log WHERE id = NEW.number_id AND tenant_id = NEW.tenant_id;
    IF NOT FOUND OR listed.phone IS NULL OR listed.valid_from >= NEW.document_received_at THEN
        RAISE EXCEPTION 'PAYEE_CALL_BACK_NUMBER: the number must have been on file before the document arrived'
            USING ERRCODE = 'check_violation';
    END IF;
    NEW.number_used := listed.phone;
    NEW.created_at := clock_timestamp();
    IF NEW.called_at <= NEW.document_received_at OR NEW.called_at > NEW.created_at THEN
        RAISE EXCEPTION 'PAYEE_CALL_BACK_TIME: the call must be after the document arrived and not in the future'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

-- ------------------------------------------------------------------------------------------------ 3. the switch

CREATE TABLE IF NOT EXISTS payee_hold_switches (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    seq         BIGINT GENERATED ALWAYS AS IDENTITY,
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    enabled     BOOLEAN NOT NULL,
    reason      TEXT NOT NULL CONSTRAINT payee_hold_switches_reason_check
                    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 2000),
    actor_id    UUID NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (actor_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS ix_payee_hold_switches_company ON payee_hold_switches (tenant_id, seq);

CREATE OR REPLACE FUNCTION payee_hold_switches_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.actor_id AND tenant_id = NEW.tenant_id
                   AND role = 'local_admin' AND status = 'active') THEN
        RAISE EXCEPTION 'PAYEE_HOLD_ACTOR: only the company''s local admin switches the hold'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

-- ------------------------------------------------------------------------------------------------ guards

DROP TRIGGER IF EXISTS payee_call_backs_guard ON payee_call_backs;
CREATE TRIGGER payee_call_backs_guard BEFORE INSERT ON payee_call_backs
    FOR EACH ROW EXECUTE FUNCTION payee_call_backs_guard();
DROP TRIGGER IF EXISTS payee_hold_switches_guard ON payee_hold_switches;
CREATE TRIGGER payee_hold_switches_guard BEFORE INSERT ON payee_hold_switches
    FOR EACH ROW EXECUTE FUNCTION payee_hold_switches_guard();

DO $$
DECLARE
    log_table TEXT;
BEGIN
    FOREACH log_table IN ARRAY ARRAY['supplier_phone_log', 'payee_call_backs', 'payee_hold_switches'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', log_table || '_append_only_row', log_table);
        EXECUTE format('CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %I FOR EACH ROW
                        EXECUTE FUNCTION agent_log_append_only()', log_table || '_append_only_row', log_table);
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', log_table || '_append_only_truncate', log_table);
        EXECUTE format('CREATE TRIGGER %I BEFORE TRUNCATE ON %I FOR EACH STATEMENT
                        EXECUTE FUNCTION agent_log_append_only()', log_table || '_append_only_truncate', log_table);
    END LOOP;
END $$;
