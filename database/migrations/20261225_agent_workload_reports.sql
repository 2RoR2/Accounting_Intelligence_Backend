-- AG-32: one workload snapshot per company and company day (plan 7.1; docs/specs/AG-32.md).
-- Additive and idempotent: one new table. No existing table, column or row changes. A fresh build runs this file a
-- second time on top of the schema file, which ends with the same text.
--
-- The daily job writes it; a second run on the same day replaces that day's row. It holds counts only.

-- The foreign key takes a short lock on tenants. Give up after 5 seconds rather than queue behind a long
-- transaction. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS agent_workload_reports (
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    report_date    DATE NOT NULL,
    method_version TEXT NOT NULL CHECK (char_length(method_version) BETWEEN 1 AND 20),
    report         JSONB NOT NULL CHECK (jsonb_typeof(report) = 'object'),
    computed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, report_date)
);
