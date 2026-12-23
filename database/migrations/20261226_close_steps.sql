-- AG-34: the close board, one row per step of an accounting period's month-end (docs/specs/AG-34.md).
-- Additive and idempotent: one new table, and one unique index on accounting_periods so that a step can only point at
-- a period of its own company. No existing column or row changes. A fresh build runs this file a second time on top of
-- the schema file, which ends with the same text.
--
-- A row holds the step's state now. Its history is the agent log: every change of status has an entry there.

-- The index and the foreign keys take short locks on existing tables. Give up after 5 seconds rather than queue behind
-- a long transaction. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

CREATE UNIQUE INDEX IF NOT EXISTS uq_accounting_periods_id_tenant ON accounting_periods (id, tenant_id);

CREATE TABLE IF NOT EXISTS close_steps (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    period_id       UUID NOT NULL,
    step_key        TEXT NOT NULL CHECK (step_key ~ '^[a-z][a-z0-9_]{0,59}$'),
    kind            TEXT NOT NULL CHECK (kind IN ('check', 'person')),
    position        INTEGER NOT NULL CHECK (position >= 0),
    blocking        BOOLEAN NOT NULL,
    owner_role      TEXT NOT NULL CHECK (owner_role IN ('agent', 'accountant', 'local_admin')),
    due_on          DATE NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'ready', 'done', 'off')),
    check_status    TEXT CHECK (check_status IN ('pass', 'fail', 'off')),
    check_detail    TEXT CHECK (char_length(check_detail) <= 2000),
    check_count     INTEGER CHECK (check_count >= 0),
    checked_at      TIMESTAMPTZ,
    pack_ids        UUID[] NOT NULL DEFAULT '{}',
    done_by         UUID,
    done_by_role    TEXT CHECK (done_by_role IN ('agent', 'accountant', 'local_admin')),
    done_at         TIMESTAMPTZ,
    done_on         DATE,
    revision        INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    reopened_count  INTEGER NOT NULL DEFAULT 0 CHECK (reopened_count >= 0),
    reopened_at     TIMESTAMPTZ,
    reopen_reason   TEXT CHECK (char_length(reopen_reason) <= 2000),
    needs_person    BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, period_id, step_key),
    FOREIGN KEY (period_id, tenant_id) REFERENCES accounting_periods (id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (done_by, tenant_id) REFERENCES users (id, tenant_id),
    -- Done has who and when; anything else has neither.
    CHECK ((status = 'done') = (done_by IS NOT NULL AND done_by_role IS NOT NULL AND done_at IS NOT NULL
                                AND done_on IS NOT NULL)),
    CHECK (status = 'done' OR (done_by IS NULL AND done_by_role IS NULL AND done_at IS NULL AND done_on IS NULL)),
    -- A coded step is done only while its check passes. A person's step is never done by an agent, and an agent's
    -- step always has a pack.
    CHECK (status <> 'done' OR kind = 'person' OR check_status IS NOT DISTINCT FROM 'pass'),
    CHECK (done_by_role IS DISTINCT FROM 'agent' OR (kind = 'check' AND cardinality(pack_ids) > 0 AND NOT needs_person)),
    CHECK ((reopened_count = 0) = (reopen_reason IS NULL))
);
