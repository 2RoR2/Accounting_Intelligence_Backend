-- RBAC-03: the platform hold (plan 15.5 rule 4, 9.2 RBAC-03; docs/specs/RBAC-03.md).
-- Additive and idempotent: one new table, two indexes, one guard function and three triggers. No existing table,
-- column, row or function changes. A fresh build runs this file a second time on top of the schema file, which
-- ends with the same text.
--
-- A Super Admin places a hold on one company (tenant_id) or on every company (tenant_id NULL), with a reason, and
-- lifts it with a reason. Each is a row: a 'placed' row, then at most one 'lifted' row that names it (hold_id) and
-- repeats its company. A hold is in force while its 'placed' row has no 'lifted' row. While one is in force the
-- held companies behave as if their own stop switch were set (services/agents/policy_store.py, stops()); the
-- company's own settings, lanes and pauses are never written, so lifting the hold gives back what it had chosen.
--
-- Rows are never changed or removed: the AG-03 guard agent_log_append_only() refuses UPDATE, DELETE and TRUNCATE
-- (AGENT_LOG_APPEND_ONLY). As with AG-01 and AG-03, the table owner can still disable a trigger; that is a
-- database-permissions question.

-- The foreign keys take a short lock on tenants and users. Give up after 5 seconds rather than queue behind a long
-- transaction and block sign-ins. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS platform_holds (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event       TEXT NOT NULL CONSTRAINT platform_holds_event_check CHECK (event IN ('placed', 'lifted')),
    hold_id     UUID REFERENCES platform_holds(id) ON DELETE RESTRICT,
    tenant_id   UUID REFERENCES tenants(id) ON DELETE RESTRICT,   -- NULL: every company
    reason      TEXT NOT NULL CONSTRAINT platform_holds_reason_check
                    CHECK (char_length(btrim(reason)) BETWEEN 1 AND 2000),
    actor_id    UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT platform_holds_lift_names_hold CHECK ((event = 'lifted') = (hold_id IS NOT NULL))
);

-- One lift per hold; the holds in force are read by company on every policy load.
CREATE UNIQUE INDEX IF NOT EXISTS uq_platform_holds_one_lift ON platform_holds (hold_id) WHERE event = 'lifted';
CREATE INDEX IF NOT EXISTS idx_platform_holds_placed ON platform_holds (tenant_id) WHERE event = 'placed';

-- A 'lifted' row names a 'placed' row of the same company (or of every company), and the one who places or lifts
-- a hold is a Super Admin.
CREATE OR REPLACE FUNCTION platform_holds_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.actor_id AND role = 'super_admin') THEN
        RAISE EXCEPTION 'PLATFORM_HOLD_ACTOR: only a Super Admin places or lifts a platform hold'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.event = 'lifted' AND NOT EXISTS (
            SELECT 1 FROM platform_holds p
            WHERE p.id = NEW.hold_id AND p.event = 'placed' AND p.tenant_id IS NOT DISTINCT FROM NEW.tenant_id) THEN
        RAISE EXCEPTION 'PLATFORM_HOLD_LIFT: a lifted row names a placed hold of the same scope'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS platform_holds_guard ON platform_holds;
CREATE TRIGGER platform_holds_guard BEFORE INSERT ON platform_holds
    FOR EACH ROW EXECUTE FUNCTION platform_holds_guard();
DROP TRIGGER IF EXISTS platform_holds_append_only_row ON platform_holds;
CREATE TRIGGER platform_holds_append_only_row BEFORE UPDATE OR DELETE ON platform_holds
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS platform_holds_append_only_truncate ON platform_holds;
CREATE TRIGGER platform_holds_append_only_truncate BEFORE TRUNCATE ON platform_holds
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();
