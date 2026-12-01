-- Temporary, tenant-bound, read-only access for Super Admin support work.
CREATE TABLE IF NOT EXISTS support_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    admin_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL CHECK (btrim(reason) <> ''),
    permission TEXT NOT NULL DEFAULT 'READ_ONLY' CHECK (permission = 'READ_ONLY'),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked', 'expired')),
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    last_accessed_at TIMESTAMPTZ,
    access_count INTEGER NOT NULL DEFAULT 0 CHECK (access_count >= 0),
    CONSTRAINT support_session_expiry_after_grant CHECK (expires_at > granted_at),
    CONSTRAINT support_session_revoked_at CHECK (status <> 'revoked' OR revoked_at IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_support_sessions_admin_status
    ON support_sessions (admin_id, status, expires_at);
CREATE INDEX IF NOT EXISTS idx_support_sessions_tenant_created
    ON support_sessions (tenant_id, granted_at DESC);
