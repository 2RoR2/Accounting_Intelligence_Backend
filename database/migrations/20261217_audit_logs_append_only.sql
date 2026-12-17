-- AG-01: the audit log is append-only. Idempotent; the same text is in the audit_logs section of the
-- consolidated schema file, so a fresh build and an upgraded database end the same.
--
-- 1. UPDATE, DELETE and TRUNCATE on audit_logs are refused with the reason code AUDIT_LOG_APPEND_ONLY.
-- 2. One change is let through: the ON DELETE SET NULL cascade of the two foreign keys. Deleting a user or
--    a company makes Postgres set audit_logs.user_id / tenant_id to NULL. The keys are kept as they are
--    (not made RESTRICT, not dropped), so users and companies can still be deleted and a deleted user's id
--    never points at a different, later row. The trigger allows an UPDATE only when
--      - it runs inside another trigger (pg_trigger_depth() > 1), which is how the foreign-key cascade
--        reaches this table; a direct UPDATE from a client runs at depth 1 and is refused, and
--      - the only columns that changed are tenant_id and user_id, and each changed only to NULL.
--    Every other column, including any column added later, must be unchanged (compared as jsonb).
-- 3. 'agent' joins the allowed role values, for the agent accounts of the agentic plan.
--
-- This stops the application, a bug or an injected statement from rewriting history. It does not stop the
-- table owner, who can still disable the trigger with DDL; that is a database-permissions question.

CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND pg_trigger_depth() > 1
       AND (NEW.tenant_id IS NOT DISTINCT FROM OLD.tenant_id OR NEW.tenant_id IS NULL)
       AND (NEW.user_id IS NOT DISTINCT FROM OLD.user_id OR NEW.user_id IS NULL)
       AND (to_jsonb(NEW) - 'tenant_id' - 'user_id') = (to_jsonb(OLD) - 'tenant_id' - 'user_id') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'AUDIT_LOG_APPEND_ONLY: audit_logs rows cannot be changed or removed (%)', TG_OP
        USING ERRCODE = 'insufficient_privilege',
              HINT = 'Write a new audit_logs row instead. Only the foreign-key cascade may set tenant_id or user_id to NULL.';
END;
$$;

DROP TRIGGER IF EXISTS audit_logs_append_only_row ON audit_logs;
CREATE TRIGGER audit_logs_append_only_row
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only();

DROP TRIGGER IF EXISTS audit_logs_append_only_truncate ON audit_logs;
CREATE TRIGGER audit_logs_append_only_truncate
    BEFORE TRUNCATE ON audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only();

-- The role check was created inline, so its name is generated; drop whichever check names the role column.
DO $$
DECLARE
    constraint_name TEXT;
BEGIN
    FOR constraint_name IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'audit_logs'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%role%'
    LOOP
        EXECUTE format('ALTER TABLE audit_logs DROP CONSTRAINT %I', constraint_name);
    END LOOP;
END $$;
ALTER TABLE audit_logs ADD CONSTRAINT audit_logs_role_check
    CHECK (role IN ('super_admin', 'local_admin', 'accountant', 'system', 'agent'));
