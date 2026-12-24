-- PostgreSQL Database schema
-- Accounting Intelligence (Group 14)
--
--  company access requests, seat limit
-- requests, the account lifecycle with forced password change, document kinds and readable
-- codes (INVOICE_100001, REC-10021, TENANT_001), exceptions, validation rules for each company,
-- a record of every document processing job, extraction runs with the state, evidence and
-- candidates of each extracted field, a history of every correction, locked standardised
-- records, and a general audit log.

-- Authentication and MFA tables are defined here so a clean schema build has
-- the same structure as an installation created through the migrations.
--
-- Run this ONE file to reset and rebuild everything from scratch.
-- Notes for the API layer are in comments next to the relevant columns.
--
-- This consolidated schema includes the review-integrity additions from
-- 002_review_integrity.sql and the credit/debit-note reconciliation additions
-- from 003_notes_and_reconciliation.sql. Those files remain additive upgrade
-- scripts for databases that were created before this consolidated version.

DROP TABLE IF EXISTS
    close_steps,
    agent_workload_reports,
    evidence_packs,
    payee_accounts,
    payee_call_backs, payee_hold_switches, supplier_phone_log,
    platform_holds,
    agent_action_events, agent_actions, agent_runs, agent_jobs, agent_review_batches, agent_supplier_levels,
    agent_lane_state, autonomy_policies,
    benchmark_demo_documents, benchmark_demo_tenants, mfa_backup_codes,
    bank_coding_decisions, bank_coding_suggestions,
    reconciliation_decisions, reconciliation_candidates, bank_transaction_anomalies, bank_transactions, bank_imports,
    po_match_decisions, po_match_proposals, coding_decisions, coding_suggestions,
    cost_centres, coa_accounts,
    audit_logs, workspace_settings, validation_rules, validation_results, standardised_records,
    vendors, purchase_orders, goods_receipts, exceptions, line_items, field_predictions, raw_extractions,
    field_corrections, pending_jobs, documents, auth_tokens, account_limit_requests, company_requests,
    mfa_recovery_requests, auth_challenges, password_challenges, auth_rate_limits, web_sessions,
    document_custom_values, custom_fields, customer_matches, customers, supplier_matches, document_status_history, workload_assignments, backup_runs,
    platform_notifications, user_permissions, role_permissions, permission_catalog,
    document_versions, export_history, review_reminders, notifications, saved_filters,
    document_tag_links, document_tags, supplier_contacts, document_comments,
    document_reconciliations, review_decisions, review_submissions, line_item_corrections, record_amendments,
    batch_documents, document_batches,
    users, tenants
CASCADE;
DROP SEQUENCE IF EXISTS document_invoice_seq, document_bill_seq, document_receipt_seq, document_credit_note_seq, document_debit_note_seq,
    tenant_code_seq, record_code_seq;
DROP FUNCTION IF EXISTS set_document_code() CASCADE;
DROP FUNCTION IF EXISTS set_tenant_code() CASCADE;
DROP FUNCTION IF EXISTS protect_field_predictions() CASCADE;
DROP FUNCTION IF EXISTS log_field_correction() CASCADE;
DROP FUNCTION IF EXISTS prevent_correction_change() CASCADE;
DROP FUNCTION IF EXISTS switch_current_extraction(UUID) CASCADE;
DROP FUNCTION IF EXISTS set_record_code() CASCADE;
DROP FUNCTION IF EXISTS prevent_record_update() CASCADE;
DROP VIEW IF EXISTS unmatched_bank_transactions, current_bank_coding, current_coding_decisions;
DROP VIEW IF EXISTS field_prediction_inconsistencies, stale_open_exceptions;
DROP VIEW IF EXISTS exceptions_with_user, bank_cash_summary;
DROP FUNCTION IF EXISTS coa_hierarchy_guard() CASCADE;
DROP FUNCTION IF EXISTS p1_append_only() CASCADE;
DROP FUNCTION IF EXISTS coding_suggestion_guard() CASCADE;
DROP FUNCTION IF EXISTS coding_decision_guard() CASCADE;
DROP FUNCTION IF EXISTS coding_decision_apply() CASCADE;
DROP FUNCTION IF EXISTS po_proposal_guard() CASCADE;
DROP FUNCTION IF EXISTS po_decision_guard() CASCADE;
DROP FUNCTION IF EXISTS po_decision_apply() CASCADE;
DROP FUNCTION IF EXISTS bank_transaction_guard() CASCADE;
DROP FUNCTION IF EXISTS recon_candidate_guard() CASCADE;
DROP FUNCTION IF EXISTS recon_candidate_after() CASCADE;
DROP FUNCTION IF EXISTS recon_candidate_edit_guard() CASCADE;
DROP FUNCTION IF EXISTS recon_decision_check() CASCADE;
DROP FUNCTION IF EXISTS recon_decision_apply() CASCADE;
DROP FUNCTION IF EXISTS exceptions_keep_resolved_time() CASCADE;
DROP FUNCTION IF EXISTS fill_current_extraction() CASCADE;
DROP FUNCTION IF EXISTS benchmark_demo_registration_immutable() CASCADE;
DROP FUNCTION IF EXISTS mfa_backup_code_guard() CASCADE;
DROP FUNCTION IF EXISTS raw_extractions_fill_metadata() CASCADE;
DROP FUNCTION IF EXISTS raw_extractions_protect() CASCADE;
DROP FUNCTION IF EXISTS exceptions_fill_uploaded_by() CASCADE;
DROP FUNCTION IF EXISTS bank_import_status_guard() CASCADE;
DROP FUNCTION IF EXISTS bank_transactions_normalise_amounts() CASCADE;
DROP FUNCTION IF EXISTS bank_coding_suggestion_guard() CASCADE;
DROP FUNCTION IF EXISTS bank_coding_decision_guard() CASCADE;
DROP FUNCTION IF EXISTS bank_coding_decision_apply() CASCADE;
DROP FUNCTION IF EXISTS audit_logs_append_only() CASCADE;
DROP FUNCTION IF EXISTS agent_log_append_only() CASCADE;
DROP FUNCTION IF EXISTS agent_log_chain_guard() CASCADE;
DROP FUNCTION IF EXISTS platform_holds_guard() CASCADE;
DROP FUNCTION IF EXISTS supplier_phone_log_write() CASCADE;
DROP FUNCTION IF EXISTS payee_call_backs_guard() CASCADE;
DROP FUNCTION IF EXISTS payee_hold_switches_guard() CASCADE;

CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- needed for gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- indexed partial-match search

-- ---------------------------------------------------------------------------
-- Companies (tenants)
-- The frontend calls these "companies". accountLimit in the frontend is seat_limit here.
-- tenant_code is the readable ID the frontend shows as Tenant ID (TENANT_001). It is made by
-- a trigger, so the API does not need to generate it. The API sends it as the company id.
-- ---------------------------------------------------------------------------
CREATE TABLE tenants (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_code          TEXT NOT NULL UNIQUE,
    name                 TEXT NOT NULL UNIQUE,
    registration_number  TEXT NOT NULL UNIQUE,
    admin_email          TEXT NOT NULL,
    seat_limit           INTEGER NOT NULL DEFAULT 10 CHECK (seat_limit >= 1),
    status               TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'suspended')),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE SEQUENCE tenant_code_seq START 1;

CREATE FUNCTION set_tenant_code() RETURNS trigger AS $$
DECLARE
    n BIGINT;
BEGIN
    IF NEW.tenant_code IS NULL OR NEW.tenant_code = '' THEN
        n := nextval('tenant_code_seq');
        NEW.tenant_code := 'TENANT_' || CASE WHEN n < 1000 THEN lpad(n::text, 3, '0') ELSE n::text END;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_set_tenant_code
    BEFORE INSERT ON tenants
    FOR EACH ROW EXECUTE FUNCTION set_tenant_code();

-- ---------------------------------------------------------------------------
-- Users
-- Seats used = users with status 'active' or 'invited' (pending invitations
-- reserve a seat). password_hash stays NULL until the account is activated.
-- The frontend role ACCOUNTANT is 'accountant' here.
-- AG-03 (end of this file) adds the role 'agent', the agent_key column and the checks that keep an agent
-- from holding a password or an authenticator; it names the role-to-company rule users_role_tenant_check.
-- ---------------------------------------------------------------------------
CREATE TABLE users (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id              UUID REFERENCES tenants(id) ON DELETE CASCADE,
    name                   TEXT NOT NULL,
    email                  TEXT NOT NULL,
    password_hash          TEXT,
    role                   TEXT NOT NULL
        CHECK (role IN ('super_admin', 'local_admin', 'accountant')),
    status                 TEXT NOT NULL DEFAULT 'invited'
        CHECK (status IN ('invited', 'active', 'disabled', 'invitation_expired')),
    must_change_password   BOOLEAN NOT NULL DEFAULT FALSE,
    avatar                 TEXT,
    invited_by             UUID REFERENCES users(id) ON DELETE SET NULL,
    invited_at             TIMESTAMPTZ,
    invitation_expires_at  TIMESTAMPTZ,
    last_login_at          TIMESTAMPTZ,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        (role = 'super_admin' AND tenant_id IS NULL)
        OR (role IN ('local_admin', 'accountant') AND tenant_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_users_email ON users (lower(email));

-- ---------------------------------------------------------------------------
-- Company access requests (landing page "Request company access")
-- employee_emails is a JSON array of strings.
-- ---------------------------------------------------------------------------
CREATE TABLE company_requests (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_name         TEXT NOT NULL,
    registration_number  TEXT NOT NULL,
    contact_name         TEXT NOT NULL,
    contact_email        TEXT NOT NULL,
    phone                TEXT,
    requested_accounts   INTEGER NOT NULL
        CHECK (requested_accounts BETWEEN 1 AND 1000),
    employee_emails      JSONB NOT NULL DEFAULT '[]'::jsonb,
    notes                TEXT,
    status               TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    rejection_reason     TEXT,
    tenant_id            UUID REFERENCES tenants(id) ON DELETE SET NULL,  -- set on approval
    reviewed_by          UUID REFERENCES users(id) ON DELETE SET NULL,
    submitted_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at          TIMESTAMPTZ
);
-- Only one pending request per contact email.
CREATE UNIQUE INDEX uq_company_requests_pending_email
    ON company_requests (lower(contact_email)) WHERE status = 'pending';

-- ---------------------------------------------------------------------------
-- Seat limit increase requests (Local Admin asks, Super Admin reviews)
-- ---------------------------------------------------------------------------
CREATE TABLE account_limit_requests (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id        UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    current_limit    INTEGER NOT NULL,
    requested_limit  INTEGER NOT NULL,
    reason           TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    review_reason    TEXT,
    reviewed_by      UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at      TIMESTAMPTZ,
    CHECK (requested_limit > current_limit)
);
-- Only one pending request per company.
CREATE UNIQUE INDEX uq_limit_requests_pending
    ON account_limit_requests (tenant_id) WHERE status = 'pending';

-- ---------------------------------------------------------------------------
-- One time tokens: account activation, email login code, password reset.
-- Store a hash of the token, never the token itself.
-- ---------------------------------------------------------------------------
CREATE TABLE auth_tokens (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose     TEXT NOT NULL
        CHECK (purpose IN ('activation', 'login_otp', 'password_reset')),
    token_hash  TEXT NOT NULL,
    expires_at  TIMESTAMPTZ NOT NULL,
    used_at     TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Documents
-- document_code is the human readable ID shown in the UI: INVOICE_100001,
-- BILL_100001, RECEIPT_100001. Numbers are assigned per kind by the sequences
-- below, through a trigger, so the API does not need to generate them.
-- Statuses follow the frontend DocumentStatus values (lowercase here).
-- ---------------------------------------------------------------------------
CREATE SEQUENCE document_invoice_seq START 100001;
CREATE SEQUENCE document_bill_seq START 100001;
CREATE SEQUENCE document_receipt_seq START 100001;
CREATE SEQUENCE document_credit_note_seq START 100001;
CREATE SEQUENCE document_debit_note_seq START 100001;

CREATE TABLE documents (
    id                        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_code             TEXT NOT NULL UNIQUE,
    tenant_id                 UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    owner_id                  UUID NOT NULL REFERENCES users(id),
    assigned_to               UUID REFERENCES users(id) ON DELETE SET NULL,
    original_filename         TEXT NOT NULL,
    kind                      TEXT NOT NULL
        CHECK (kind IN ('invoice', 'bill', 'receipt', 'credit_note', 'debit_note')),
    category                  TEXT NOT NULL
        CHECK (category IN ('accounts_payable', 'accounts_receivable')),
    storage_path              TEXT NOT NULL,
    mime_type                 TEXT NOT NULL,
    file_size_bytes           BIGINT NOT NULL
        CHECK (file_size_bytes > 0 AND file_size_bytes <= 20971520),  -- 20 MB limit, as in the frontend
    file_hash_sha256          TEXT NOT NULL,  -- used for the exact duplicate file check
    page_count                INTEGER,
    document_quality_score    NUMERIC(4,3)
        CHECK (document_quality_score IS NULL
               OR (document_quality_score >= 0 AND document_quality_score <= 1)),
    source_channel            TEXT NOT NULL DEFAULT 'upload'
        CHECK (source_channel IN ('upload', 'camera', 'email')),
    status                    TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (status IN (
            'uploaded', 'queued', 'processing', 'extracted', 'validating',
            'exception', 'in_review', 'corrected', 'validated',
            'standardised', 'completed', 'failed'
        )),
    processing_seconds        NUMERIC(6,2),
    uploaded_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    processing_started_at     TIMESTAMPTZ,
    processing_completed_at   TIMESTAMPTZ,
    updated_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
    content_revision          INTEGER NOT NULL DEFAULT 1 CHECK (content_revision >= 1),
    UNIQUE (id, tenant_id)   -- lets pending_jobs refer to a document and its company together
);

CREATE FUNCTION set_document_code() RETURNS trigger AS $$
BEGIN
    IF NEW.document_code IS NULL OR NEW.document_code = '' THEN
        NEW.document_code := upper(NEW.kind) || '_' ||
            CASE NEW.kind
                WHEN 'invoice' THEN nextval('document_invoice_seq')::text
                WHEN 'bill'    THEN nextval('document_bill_seq')::text
                WHEN 'receipt' THEN nextval('document_receipt_seq')::text
                WHEN 'credit_note' THEN nextval('document_credit_note_seq')::text
                ELSE nextval('document_debit_note_seq')::text
            END;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- document_code is NOT NULL, so the trigger fills it before the constraint is checked.
CREATE TRIGGER trg_set_document_code
    BEFORE INSERT ON documents
    FOR EACH ROW EXECUTE FUNCTION set_document_code();

-- Optional relationships between related documents, such as an invoice and its
-- credit/debit note. A relationship is informational and does not replace either document.
CREATE TABLE document_reconciliations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_document_id UUID NOT NULL,
    related_document_id UUID NOT NULL,
    relation_type TEXT NOT NULL CHECK (relation_type IN ('credit_for','debit_for','adjustment_of','related_to')),
    amount NUMERIC(14,2),
    note TEXT NOT NULL DEFAULT '',
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (source_document_id <> related_document_id),
    UNIQUE (tenant_id, source_document_id, related_document_id, relation_type),
    FOREIGN KEY (source_document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (related_document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE
);

-- ---------------------------------------------------------------------------
-- Pending jobs: the database keeps the written record of every document processing job.
-- Redis only carries a message saying "try job X". This table decides who may run it.
-- The Redis job id is dispatch_token, a fresh value for every dispatch, never reused.
-- attempt_count goes up only when a worker claims the job. dispatch_count goes up on every send to Redis.
-- A document with job history cannot be hard deleted (ON DELETE RESTRICT).
-- The statements the dispatcher, workers and recovery are meant to run, and the rollback steps,
-- are in pending_jobs_usage.sql.
-- ---------------------------------------------------------------------------
CREATE TABLE pending_jobs (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id              UUID NOT NULL,
    document_id            UUID NOT NULL,
    status                 TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'dispatched', 'processing', 'succeeded', 'failed', 'cancelled')),

    -- attempts: attempt_count counts worker claims only. dispatch_count counts sends to Redis.
    attempt_count          INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts           INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    dispatch_count         INTEGER NOT NULL DEFAULT 0 CHECK (dispatch_count >= 0),
    next_attempt_at        TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- dispatch lease: the job was handed to Redis and nobody has claimed it yet
    dispatch_token         UUID,           -- also the Redis job id for this dispatch
    dispatched_at          TIMESTAMPTZ,
    dispatch_expires_at    TIMESTAMPTZ,

    -- processing lease: a worker owns the job until processing_expires_at
    claim_token            UUID,           -- the worker ownership token, checked on every guarded write
    claimed_at             TIMESTAMPTZ,
    heartbeat_at           TIMESTAMPTZ,
    processing_expires_at  TIMESTAMPTZ,

    -- outcome
    last_error             TEXT,
    finished_at            TIMESTAMPTZ,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now(),   -- set by the code that changes the row

    -- the document must belong to the same company as the job
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents (id, tenant_id) ON DELETE RESTRICT,

    CHECK (attempt_count <= max_attempts),
    CHECK (status <> 'dispatched' OR (dispatch_token IS NOT NULL AND dispatch_expires_at IS NOT NULL)),
    CHECK (status <> 'processing' OR (claim_token IS NOT NULL AND processing_expires_at IS NOT NULL)),
    CHECK (status NOT IN ('succeeded', 'failed', 'cancelled') OR finished_at IS NOT NULL)
);

-- A document can have only one open job at a time. A finished job does not block a later reprocess.
CREATE UNIQUE INDEX uq_pending_jobs_open_document
    ON pending_jobs (document_id) WHERE status IN ('pending', 'dispatched', 'processing');

-- The dispatcher looks for jobs that are due.
CREATE INDEX idx_pending_jobs_due
    ON pending_jobs (next_attempt_at) WHERE status = 'pending';
-- Recovery looks for leases that have run out.
CREATE INDEX idx_pending_jobs_dispatch_expiry
    ON pending_jobs (dispatch_expires_at) WHERE status = 'dispatched';
CREATE INDEX idx_pending_jobs_processing_expiry
    ON pending_jobs (processing_expires_at) WHERE status = 'processing';
-- Lists for one company.
CREATE INDEX idx_pending_jobs_tenant_status
    ON pending_jobs (tenant_id, status);

-- ---------------------------------------------------------------------------
-- One row for each extraction run of a document. A rerun adds a row and never changes an old one.
-- raw_json holds the complete M2 public result exactly as published, including the original method
-- names, the inference attempt status and the model information.
-- routing_decision is the route M2 chose. It does not prove that a model ran. For example, a
-- vlm_candidate route can end as human_review when inference is disabled.
-- is_current marks the run the screens show. Never set it by hand: call switch_current_extraction(run_id),
-- which moves is_current atomically and rejects reruns over accountant-reviewed values.
-- service_run_id is unique, so saving the same M2 run twice cannot create a duplicate.
-- ---------------------------------------------------------------------------
CREATE TABLE raw_extractions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id       UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    run_number        INTEGER NOT NULL CHECK (run_number >= 1),
    is_current        BOOLEAN NOT NULL DEFAULT FALSE,
    routing_decision  TEXT NOT NULL
        CHECK (routing_decision IN ('parser_only', 'vlm_candidate', 'human_review')),
    service_run_id    TEXT UNIQUE,
    schema_version    TEXT,
    pending_job_id    UUID REFERENCES pending_jobs(id) ON DELETE RESTRICT,
    raw_json          JSONB NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, run_number),
    UNIQUE (id, document_id)
);

-- At most one current run for each document.
CREATE UNIQUE INDEX uq_raw_extractions_current ON raw_extractions (document_id) WHERE is_current;


-- ---------------------------------------------------------------------------
-- Per field extraction result, for one extraction run. Rows are never overwritten by a rerun.
-- field_key matches the frontend keys: supplier, invoice, date, due, reference, customer, currency,
-- subtotal, tax, discount, total, and so on. The M2 names map to them in the adapter:
--   supplier_name > supplier, invoice_number > invoice, invoice_date > date, currency > currency,
--   subtotal > subtotal, tax_amount > tax, total_amount > total.
-- Three values are kept separately, as the Handoff Pack asks:
--   raw_value        = the text exactly as the extractor read it (M2 raw_text)
--   normalized_value = the cleaned value from the extractor (M2 value, frontend field: original)
--   current_value    = the value now in use, after any human correction (frontend field: value)
-- extraction_state is the M2 state of the field. confidence is NULL when the extractor gives no
-- numeric score. NULL is not zero, and no artificial score is ever generated.
-- resolution is the M2 reconciliation outcome. An AI candidate never replaces the parser value:
-- while resolution is candidate_for_review, current_value stays NULL until a person corrects it.
-- evidence is a JSON array that keeps the full M2 evidence objects (page, bbox, bbox_original,
-- page_size, source_ref, coordinate_units, text). The API converts bbox to x, y, width, height for
-- the frontend if it needs them.
-- candidates is a JSON array of candidates, each marked with source parser or ai and auto_accepted
-- false. Extracted values cannot be edited after saving: only current_value, corrected_by and
-- corrected_at can change, and every change to current_value is written to field_corrections.
-- confidence, when present, is 0 to 1. The API multiplies by 100 for the frontend.
-- ---------------------------------------------------------------------------
CREATE TABLE field_predictions (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    extraction_id      UUID NOT NULL,
    document_id        UUID NOT NULL,
    field_key          TEXT NOT NULL,
    field_label        TEXT NOT NULL,
    extraction_state   TEXT NOT NULL
        CHECK (extraction_state IN ('resolved', 'missing', 'ambiguous', 'conflict', 'unsupported', 'unreadable')),
    resolution         TEXT
        CHECK (resolution IN ('parser_preserved', 'candidate_for_review', 'unresolved_missing')),
    raw_value          TEXT,
    normalized_value   TEXT,
    current_value      TEXT,
    confidence         NUMERIC(4,3)
        CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    evidence           JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(evidence) = 'array'),
    candidates         JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(candidates) = 'array'),
    extraction_method  TEXT NOT NULL DEFAULT 'PARSER'
        CHECK (extraction_method IN ('VLM', 'OCR', 'PARSER', 'MANUAL_CORRECTION')),
    model_name         TEXT,
    model_version      TEXT,
    schema_version     TEXT NOT NULL DEFAULT '1.0',
    corrected_by       UUID REFERENCES users(id) ON DELETE SET NULL,
    corrected_at       TIMESTAMPTZ,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (extraction_id, document_id) REFERENCES raw_extractions (id, document_id) ON DELETE RESTRICT,
    UNIQUE (extraction_id, field_key),
    CHECK (resolution IS DISTINCT FROM 'candidate_for_review' OR current_value IS NULL OR corrected_at IS NOT NULL)
);

CREATE FUNCTION protect_field_predictions() RETURNS trigger AS $$
BEGIN
    IF NEW.extraction_id IS DISTINCT FROM OLD.extraction_id
       OR NEW.document_id IS DISTINCT FROM OLD.document_id
       OR NEW.field_key IS DISTINCT FROM OLD.field_key
       OR NEW.field_label IS DISTINCT FROM OLD.field_label
       OR NEW.extraction_state IS DISTINCT FROM OLD.extraction_state
       OR NEW.resolution IS DISTINCT FROM OLD.resolution
       OR NEW.raw_value IS DISTINCT FROM OLD.raw_value
       OR NEW.normalized_value IS DISTINCT FROM OLD.normalized_value
       OR NEW.confidence IS DISTINCT FROM OLD.confidence
       OR NEW.evidence IS DISTINCT FROM OLD.evidence
       OR NEW.candidates IS DISTINCT FROM OLD.candidates
       OR NEW.extraction_method IS DISTINCT FROM OLD.extraction_method
       OR NEW.model_name IS DISTINCT FROM OLD.model_name
       OR NEW.model_version IS DISTINCT FROM OLD.model_version
       OR NEW.schema_version IS DISTINCT FROM OLD.schema_version
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'Extracted values are read only. Only current_value, corrected_by and corrected_at can change.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_field_predictions_protect
    BEFORE UPDATE ON field_predictions
    FOR EACH ROW EXECUTE FUNCTION protect_field_predictions();

-- ---------------------------------------------------------------------------
-- Correction history. One row for every change to a current_value, written by a trigger so the
-- API cannot forget it. Rows can never be changed or deleted.
-- ---------------------------------------------------------------------------
CREATE TABLE field_corrections (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    field_prediction_id  UUID NOT NULL REFERENCES field_predictions(id) ON DELETE RESTRICT,
    old_value            TEXT,
    new_value            TEXT,
    corrected_by         UUID REFERENCES users(id),
    corrected_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE FUNCTION log_field_correction() RETURNS trigger AS $$
BEGIN
    IF NEW.current_value IS DISTINCT FROM OLD.current_value THEN
        INSERT INTO field_corrections (field_prediction_id, old_value, new_value, corrected_by, corrected_at)
        VALUES (NEW.id, OLD.current_value, NEW.current_value, NEW.corrected_by, COALESCE(NEW.corrected_at, clock_timestamp()));
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_field_predictions_log
    AFTER UPDATE ON field_predictions
    FOR EACH ROW EXECUTE FUNCTION log_field_correction();

CREATE FUNCTION prevent_correction_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'The correction history cannot be changed or deleted.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_field_corrections_append_only
    BEFORE UPDATE OR DELETE ON field_corrections
    FOR EACH ROW EXECUTE FUNCTION prevent_correction_change();


-- ---------------------------------------------------------------------------
-- Rerun policy: save all fields/items, then switch within the same transaction.
-- Reviewed corrections and approved records require an explicit amendment.
-- Automatic correction carry-forward is not approved. Old predictions remain
-- immutable history; content_revision is incremented by the persistence caller.
-- ---------------------------------------------------------------------------
CREATE FUNCTION switch_current_extraction(new_extraction UUID) RETURNS INTEGER AS $$
DECLARE
    doc            UUID;
    old_extraction UUID;
BEGIN
    SELECT document_id INTO doc FROM raw_extractions WHERE id = new_extraction;
    IF doc IS NULL THEN
        RAISE EXCEPTION 'Unknown extraction run.';
    END IF;
    PERFORM 1 FROM documents WHERE id = doc FOR UPDATE;
    SELECT id INTO old_extraction FROM raw_extractions WHERE document_id = doc AND is_current;
    IF old_extraction = new_extraction THEN
        RETURN 0;
    END IF;
    IF EXISTS (SELECT 1 FROM documents WHERE id = doc AND status IN ('completed','standardised'))
       OR EXISTS (SELECT 1 FROM standardised_records WHERE document_id = doc)
       OR EXISTS (SELECT 1 FROM review_decisions rd JOIN documents d
           ON d.id = rd.document_id AND d.tenant_id = rd.tenant_id
           WHERE d.id = doc AND rd.decision = 'approved'
             AND rd.approved_content_revision = d.content_revision) THEN
        RAISE EXCEPTION 'Approved documents require an explicit amendment.';
    END IF;
    IF EXISTS (SELECT 1 FROM field_predictions
           WHERE extraction_id = old_extraction AND corrected_at IS NOT NULL)
       OR EXISTS (SELECT 1 FROM line_item_corrections WHERE document_id = doc) THEN
        RAISE EXCEPTION 'Reviewed corrections exist; re-extraction requires an explicit amendment.';
    END IF;
    IF old_extraction IS NOT NULL THEN
        UPDATE raw_extractions SET is_current = FALSE WHERE id = old_extraction;
    END IF;
    UPDATE raw_extractions SET is_current = TRUE WHERE id = new_extraction;
    RETURN 0;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- Line items belong to an extraction run, so a rerun adds its own rows and keeps the old ones.
-- The frontend shows them and does not edit them.
-- A cell the extractor could not resolve is saved as NULL, so one unclear cell never stops the whole
-- save. field_states, evidence and candidates are JSON objects keyed by cell name (description,
-- quantity, unit_price, amount) and keep the M2 state, evidence and candidates of each cell.
-- ---------------------------------------------------------------------------
CREATE TABLE line_items (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    extraction_id  UUID NOT NULL,
    document_id    UUID NOT NULL,
    line_number    INTEGER NOT NULL,
    description    TEXT,
    quantity       NUMERIC(14,3),
    unit_price     NUMERIC(14,4),
    amount         NUMERIC(14,2),
    field_states   JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(field_states) = 'object'),
    evidence       JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evidence) = 'object'),
    candidates     JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(candidates) = 'object'),
    FOREIGN KEY (extraction_id, document_id) REFERENCES raw_extractions (id, document_id) ON DELETE RESTRICT,
    UNIQUE (extraction_id, line_number)
);

CREATE TABLE line_item_corrections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    line_item_id UUID NOT NULL REFERENCES line_items(id) ON DELETE RESTRICT,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    field_key TEXT NOT NULL CHECK (field_key IN ('description','quantity','unit_price','amount')),
    old_value TEXT,
    new_value TEXT,
    corrected_by UUID NOT NULL REFERENCES users(id),
    corrected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (line_item_id, field_key, corrected_at)
);

-- ---------------------------------------------------------------------------
-- Exceptions raised when validation fails or flags a warning.
-- type is not restricted, because the exception list is still growing.
-- The frontend currently uses TOTAL_MISMATCH, MISSING_INVOICE,
-- DUPLICATE_INVOICE, and LOW_CONFIDENCE.
-- note holds the correction note entered on "Save and revalidate".
-- ---------------------------------------------------------------------------
CREATE TABLE exceptions (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    type         TEXT NOT NULL,
    severity     TEXT NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    assigned_to  UUID REFERENCES users(id) ON DELETE SET NULL,
    status       TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'assigned', 'in_review', 'resolved')),
    message      TEXT NOT NULL,
    note         TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at  TIMESTAMPTZ
);

-- Versioned result for every validation rule/check at a document revision.
CREATE TABLE validation_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    tenant_id UUID NOT NULL,
    content_revision INTEGER NOT NULL CHECK (content_revision >= 1),
    rule_id TEXT NOT NULL,
    rule_source TEXT NOT NULL DEFAULT 'SAIC',
    rule_version TEXT NOT NULL DEFAULT 'validation-v1',
    document_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('passed','failed','not_checked','warning')),
    severity TEXT NOT NULL CHECK (severity IN ('info','medium','high','blocking')),
    field_key TEXT,
    actual_value TEXT,
    expected_value TEXT,
    difference TEXT,
    prevents_approval BOOLEAN NOT NULL DEFAULT FALSE,
    requires_review BOOLEAN NOT NULL DEFAULT TRUE,
    message TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE RESTRICT
);
CREATE INDEX idx_validation_results_revision ON validation_results(document_id, content_revision, created_at);

-- ---------------------------------------------------------------------------
-- Suppliers, one set per company (optional resolved entity for vendor matching).
-- ---------------------------------------------------------------------------
CREATE TABLE vendors (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id            UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_name          TEXT NOT NULL,
    registration_number  TEXT,
    address              TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, vendor_name)
);
CREATE UNIQUE INDEX uq_vendors_id_tenant ON vendors(id, tenant_id);

-- Purchase orders and goods receipts used by optional AP matching.
CREATE TABLE purchase_orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_id UUID,
    po_number TEXT NOT NULL,
    order_date DATE,
    currency CHAR(3),
    total_amount NUMERIC(14,2) CHECK (total_amount >= 0),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('draft','open','partially_received','closed','cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, po_number),
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE RESTRICT
);
ALTER TABLE purchase_orders
    ADD CONSTRAINT uq_purchase_orders_id_tenant UNIQUE (id, tenant_id);
CREATE TABLE purchase_order_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    purchase_order_id UUID NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
    line_number INTEGER NOT NULL CHECK (line_number >= 1),
    description TEXT NOT NULL,
    quantity NUMERIC(14,3) NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(14,4) NOT NULL CHECK (unit_price >= 0),
    amount NUMERIC(14,2) NOT NULL CHECK (amount >= 0),
    UNIQUE (purchase_order_id, line_number)
);
CREATE TABLE goods_receipts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    purchase_order_id UUID NOT NULL,
    receipt_number TEXT NOT NULL,
    received_date DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'received' CHECK (status IN ('draft','received','cancelled')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, receipt_number),
    FOREIGN KEY (purchase_order_id) REFERENCES purchase_orders(id) ON DELETE RESTRICT
);
CREATE TABLE goods_receipt_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    goods_receipt_id UUID NOT NULL REFERENCES goods_receipts(id) ON DELETE CASCADE,
    purchase_order_line_id UUID REFERENCES purchase_order_lines(id) ON DELETE RESTRICT,
    line_number INTEGER NOT NULL CHECK (line_number >= 1),
    description TEXT NOT NULL,
    quantity NUMERIC(14,3) NOT NULL CHECK (quantity > 0),
    UNIQUE (goods_receipt_id, line_number)
);
CREATE INDEX idx_purchase_orders_tenant_status ON purchase_orders(tenant_id, status);
CREATE INDEX idx_goods_receipts_po ON goods_receipts(purchase_order_id, received_date);

CREATE TABLE customers (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    customer_name       TEXT NOT NULL,
    registration_number TEXT,
    address             TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, customer_name)
);
CREATE UNIQUE INDEX uq_customers_id_tenant ON customers(id, tenant_id);

CREATE TABLE customer_matches (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id    UUID NOT NULL,
    customer_id    UUID,
    candidate_name TEXT NOT NULL,
    confidence     NUMERIC(4,3) CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    source         TEXT NOT NULL CHECK (source IN ('ai','rule','manual')),
    decision       TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending','accepted','rejected')),
    decided_by     UUID REFERENCES users(id) ON DELETE SET NULL,
    decided_at     TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (customer_id, tenant_id) REFERENCES customers(id, tenant_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------------
-- Standardised records: one per document, immutable once created.
-- record_code is the readable ID the frontend shows as Record ID and writes in the first
-- column of the CSV export (REC-10021). It is made by a trigger. The API sends it as the id.
-- invoice_date and the amounts can be empty, because a company can switch the date and total
-- checks off in its validation rules.
-- There is no unique constraint on supplier and invoice number: duplicate checking is a
-- setting for each company, so it is done by validation and not forced by the database.
-- The columns are the fields used for lists, search, duplicate checks and CSV
-- export (Record ID, Category, Invoice, Supplier, Invoice date, Subtotal, Tax,
-- Discount, Total, Currency, Validation). snapshot holds the whole canonical record
-- (see canonical_accounting_record_schema_v2.json), exactly as it was when the record was created.
-- ---------------------------------------------------------------------------
CREATE TABLE standardised_records (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    record_code        TEXT NOT NULL UNIQUE,
    document_id        UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    revision_number    INTEGER NOT NULL DEFAULT 1 CHECK (revision_number >= 1),
    supersedes_record_id UUID REFERENCES standardised_records(id) ON DELETE RESTRICT,
    tenant_id          UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_id          UUID REFERENCES vendors(id),
    vendor_match_confidence NUMERIC(4,3)
        CHECK (vendor_match_confidence IS NULL
               OR (vendor_match_confidence >= 0 AND vendor_match_confidence <= 1)),
    category           TEXT NOT NULL
        CHECK (category IN ('accounts_payable', 'accounts_receivable')),
    supplier_name      TEXT,
    buyer_name         TEXT,
    invoice_number     TEXT,
    reference_number   TEXT,
    invoice_date       DATE,
    due_date           DATE,
    currency           CHAR(3) NOT NULL DEFAULT 'MYR',
    subtotal           NUMERIC(14,2),
    discount           NUMERIC(14,2) DEFAULT 0,
    tax_amount         NUMERIC(14,2),
    total_amount       NUMERIC(14,2),
    validation_status  TEXT NOT NULL DEFAULT 'passed'
        CHECK (validation_status IN ('passed')),
    validated_at       TIMESTAMPTZ,
    snapshot           JSONB NOT NULL,
    created_by         UUID REFERENCES users(id),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
    ,UNIQUE (document_id, revision_number)
);

-- Composite tenant identity is referenced by later tenant-scoped foreign keys.
-- Define it with the table so a clean current-schema bootstrap works in tests
-- and fresh deployments; the idempotent migration below remains for existing DBs.
ALTER TABLE standardised_records
    ADD CONSTRAINT uq_standardised_records_id_tenant UNIQUE (id, tenant_id);

CREATE TABLE record_amendments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    original_record_id UUID NOT NULL REFERENCES standardised_records(id) ON DELETE RESTRICT,
    replacement_record_id UUID UNIQUE REFERENCES standardised_records(id) ON DELETE RESTRICT,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    requested_by UUID NOT NULL REFERENCES users(id),
    approved_by UUID REFERENCES users(id),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    status TEXT NOT NULL DEFAULT 'requested' CHECK (status IN ('requested','approved','rejected','completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    approved_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE TABLE custom_fields (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    field_key TEXT NOT NULL,
    label TEXT NOT NULL,
    field_type TEXT NOT NULL CHECK (field_type IN ('text','number','date','boolean','select')),
    options JSONB NOT NULL DEFAULT '[]'::jsonb,
    required BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, field_key)
);

CREATE TABLE document_custom_values (
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    field_id UUID NOT NULL REFERENCES custom_fields(id) ON DELETE CASCADE,
    value JSONB NOT NULL,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, field_id)
);

CREATE SEQUENCE record_code_seq START 10001;

CREATE FUNCTION set_record_code() RETURNS trigger AS $$
BEGIN
    IF NEW.record_code IS NULL OR NEW.record_code = '' THEN
        NEW.record_code := 'REC-' || nextval('record_code_seq')::text;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_set_record_code
    BEFORE INSERT ON standardised_records
    FOR EACH ROW EXECUTE FUNCTION set_record_code();

CREATE FUNCTION prevent_record_update() RETURNS trigger AS $$
BEGIN
    IF NEW.is_current IS DISTINCT FROM OLD.is_current
       AND (to_jsonb(NEW) - 'is_current') = (to_jsonb(OLD) - 'is_current') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'Standardised records are immutable.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_records_immutable
    BEFORE UPDATE ON standardised_records
    FOR EACH ROW EXECUTE FUNCTION prevent_record_update();

-- ---------------------------------------------------------------------------
-- Validation rules, one row per company (created with defaults on approval).
-- confidence_threshold is stored as 0 to 1 (frontend shows it as a percentage).
-- ---------------------------------------------------------------------------
CREATE TABLE validation_rules (
    tenant_id               UUID PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    require_supplier        BOOLEAN NOT NULL DEFAULT TRUE,
    require_invoice_number  BOOLEAN NOT NULL DEFAULT TRUE,
    validate_date           BOOLEAN NOT NULL DEFAULT TRUE,
    validate_total          BOOLEAN NOT NULL DEFAULT TRUE,
    check_duplicate         BOOLEAN NOT NULL DEFAULT TRUE,
    require_invoice_number_for_invoice BOOLEAN NOT NULL DEFAULT TRUE,
    require_reference_for_bill        BOOLEAN NOT NULL DEFAULT TRUE,
    require_receipt_identifier        BOOLEAN NOT NULL DEFAULT FALSE,
    approval_limit_amount             NUMERIC(14,2),
    approval_limit_currency            CHAR(3),
    require_po_for_ap                  BOOLEAN NOT NULL DEFAULT FALSE,
    require_grn_for_ap                 BOOLEAN NOT NULL DEFAULT FALSE,
    confidence_threshold    NUMERIC(3,2) NOT NULL DEFAULT 0.80
        CHECK (confidence_threshold >= 0 AND confidence_threshold <= 1),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Workspace preferences. tenant_id NULL = platform settings for SAIC.
-- ---------------------------------------------------------------------------
CREATE TABLE workspace_settings (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID REFERENCES tenants(id) ON DELETE CASCADE,
    timezone       TEXT NOT NULL DEFAULT 'Asia/Kuala_Lumpur',
    notifications  TEXT NOT NULL DEFAULT 'enabled',
    session_timeout_minutes INTEGER NOT NULL DEFAULT 480 CHECK (session_timeout_minutes IN (15, 30, 60, 480)),
    default_document_view TEXT NOT NULL DEFAULT 'all' CHECK (default_document_view IN ('all', 'exceptions', 'review')),
    email_assignment_notifications BOOLEAN NOT NULL DEFAULT TRUE,
    processing_status_notifications BOOLEAN NOT NULL DEFAULT TRUE,
    upload_max_size_mb INTEGER NOT NULL DEFAULT 20 CHECK (upload_max_size_mb BETWEEN 1 AND 20),
    allow_camera_uploads BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_workspace_settings_scope
    ON workspace_settings ((COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid)));

-- ---------------------------------------------------------------------------
-- General audit log. Covers uploads, corrections, approvals, invitations and
-- Support View access (action SUPPORT_VIEW_ACCESSED, resource = record, details
-- = the reason given). resource holds the readable code of what was acted on (document code,
-- record code, or company name). user_name is kept as a snapshot. user_id NULL = system.
-- The API should hide extracted financial values from SAIC in audit details.
-- Append-only (AG-01, migration 20261217_audit_logs_append_only.sql): UPDATE, DELETE and TRUNCATE are
-- refused with AUDIT_LOG_APPEND_ONLY. The one exception is the ON DELETE SET NULL cascade below: deleting a
-- user or company may set user_id / tenant_id to NULL once that user or company row is gone, and nothing
-- else on the row may change.
-- role 'agent' is for the agent accounts of the agentic plan.
-- ---------------------------------------------------------------------------
CREATE TABLE audit_logs (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID REFERENCES tenants(id) ON DELETE SET NULL,
    user_id     UUID REFERENCES users(id) ON DELETE SET NULL,
    user_name   TEXT NOT NULL,
    role        TEXT NOT NULL
        CONSTRAINT audit_logs_role_check
        CHECK (role IN ('super_admin', 'local_admin', 'accountant', 'system', 'agent')),
    action      TEXT NOT NULL,
    resource    TEXT NOT NULL,
    details     TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- A direct UPDATE runs at trigger depth 1 and is refused. The foreign-key cascade reaches this table from
-- inside the referential trigger (depth 2 or more). tenant_id and user_id may change only to NULL, and only
-- when the parent row no longer exists, so another trigger cannot blank the links of a live company or user.
-- Every other column, including any added later, is compared as jsonb and must be unchanged.
CREATE OR REPLACE FUNCTION audit_logs_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE'
       AND pg_trigger_depth() > 1
       AND (NEW.tenant_id IS NOT DISTINCT FROM OLD.tenant_id
            OR (NEW.tenant_id IS NULL AND NOT EXISTS (SELECT 1 FROM tenants WHERE id = OLD.tenant_id)))
       AND (NEW.user_id IS NOT DISTINCT FROM OLD.user_id
            OR (NEW.user_id IS NULL AND NOT EXISTS (SELECT 1 FROM users WHERE id = OLD.user_id)))
       AND (to_jsonb(NEW) - 'tenant_id' - 'user_id') = (to_jsonb(OLD) - 'tenant_id' - 'user_id') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'AUDIT_LOG_APPEND_ONLY: audit_logs rows cannot be changed or removed (%)', TG_OP
        USING ERRCODE = 'insufficient_privilege',
              HINT = 'Write a new audit_logs row instead. Only the foreign-key cascade may set tenant_id or user_id to NULL.';
END;
$$;

CREATE TRIGGER audit_logs_append_only_row
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only();

CREATE TRIGGER audit_logs_append_only_truncate
    BEFORE TRUNCATE ON audit_logs
    FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only();

-- ---------------------------------------------------------------------------
-- Indexes for the lookups the app does most often
-- ---------------------------------------------------------------------------
CREATE INDEX idx_users_tenant ON users(tenant_id);
CREATE INDEX idx_auth_tokens_user ON auth_tokens(user_id, purpose);
CREATE INDEX idx_documents_tenant_status ON documents(tenant_id, status);
CREATE INDEX idx_documents_filename_search ON documents USING gin (lower(original_filename) gin_trgm_ops);
CREATE INDEX idx_documents_owner ON documents(owner_id);
CREATE INDEX idx_documents_file_hash ON documents(tenant_id, file_hash_sha256);
CREATE INDEX idx_documents_assigned ON documents(assigned_to);
CREATE INDEX idx_raw_extractions_document ON raw_extractions(document_id);
CREATE INDEX idx_field_predictions_document ON field_predictions(document_id);
CREATE INDEX idx_field_predictions_extraction ON field_predictions(extraction_id);
CREATE INDEX idx_field_corrections_prediction ON field_corrections(field_prediction_id);
-- Duplicate invoice check: find other documents with the same invoice or supplier value.
CREATE INDEX idx_field_predictions_key_value ON field_predictions(field_key, current_value);
CREATE INDEX idx_field_predictions_value_search ON field_predictions USING gin (lower(coalesce(current_value, normalized_value, raw_value, '')) gin_trgm_ops);
CREATE INDEX idx_line_items_document ON line_items(document_id);
CREATE INDEX idx_exceptions_document ON exceptions(document_id);
CREATE INDEX idx_exceptions_tenant_status ON exceptions(tenant_id, status);
CREATE INDEX idx_records_tenant_created ON standardised_records(tenant_id, created_at);
CREATE INDEX idx_records_duplicate_lookup ON standardised_records(tenant_id, supplier_name, invoice_number);
CREATE INDEX idx_records_amount ON standardised_records(tenant_id, total_amount);
CREATE INDEX idx_records_business_search ON standardised_records USING gin (lower(coalesce(supplier_name, '') || ' ' || coalesce(buyer_name, '') || ' ' || coalesce(invoice_number, '') || ' ' || coalesce(reference_number, '')) gin_trgm_ops);
CREATE INDEX idx_audit_tenant_created ON audit_logs(tenant_id, created_at);

-- ---------------------------------------------------------------------------
-- Authentication, MFA, and recovery
-- ---------------------------------------------------------------------------
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret_enc TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS web_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    session_id UUID NOT NULL DEFAULT gen_random_uuid()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_web_sessions_session_id ON web_sessions(session_id);
CREATE INDEX IF NOT EXISTS idx_web_sessions_expiry ON web_sessions(expires_at);

CREATE TABLE IF NOT EXISTS password_challenges (
    email TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    sent_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts INTEGER NOT NULL DEFAULT 0,
    grant_hash TEXT,
    grant_expires_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS auth_rate_limits (
    key TEXT PRIMARY KEY,
    window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
    hits INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS auth_challenges (
    challenge_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    pending_totp_secret_enc TEXT,
    email_code_hash TEXT,
    method TEXT NOT NULL DEFAULT 'totp',
    expires_at TIMESTAMPTZ NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);

-- One-time MFA recovery codes. Only the digest is stored; plaintext codes are
-- returned once at generation time and are never recoverable from the DB.
CREATE TABLE IF NOT EXISTS mfa_backup_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    used_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_mfa_backup_codes_user_unused
    ON mfa_backup_codes(user_id) WHERE used_at IS NULL;

CREATE TABLE IF NOT EXISTS mfa_recovery_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    requester_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    target_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ,
    reviewed_by UUID REFERENCES users(id),
    UNIQUE (target_user_id, status)
);

-- ---------------------------------------------------------------------------
-- Accountant workflow extensions
-- These tables support digital shoebox batches, formal review history,
-- collaboration, supplier contacts, organisation, reminders, exports and
-- document version traceability. They are intentionally append/history-aware.
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS document_batches (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_by      UUID NOT NULL REFERENCES users(id),
    name            TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'queued', 'processing', 'review', 'completed', 'failed', 'cancelled')),
    total_documents INTEGER NOT NULL DEFAULT 0 CHECK (total_documents >= 0),
    processed_documents INTEGER NOT NULL DEFAULT 0 CHECK (processed_documents >= 0),
    failed_documents INTEGER NOT NULL DEFAULT 0 CHECK (failed_documents >= 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    CHECK (processed_documents + failed_documents <= total_documents)
);

CREATE TABLE IF NOT EXISTS batch_documents (
    batch_id     UUID NOT NULL REFERENCES document_batches(id) ON DELETE CASCADE,
    document_id  UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL CHECK (position >= 1),
    status       TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'processing', 'review', 'completed', 'failed')),
    error        TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (batch_id, document_id),
    UNIQUE (batch_id, position)
);

CREATE TABLE IF NOT EXISTS review_submissions (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id    UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    submitted_by   UUID NOT NULL REFERENCES users(id),
    decision       TEXT NOT NULL CHECK (decision IN ('submitted', 'approved', 'rejected', 'returned')),
    note           TEXT NOT NULL DEFAULT '',
    content_revision INTEGER NOT NULL DEFAULT 1 CHECK (content_revision >= 1),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE review_submissions ADD COLUMN IF NOT EXISTS content_revision INTEGER NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS review_decisions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    submission_id   UUID NOT NULL REFERENCES review_submissions(id) ON DELETE RESTRICT,
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    reviewed_by     UUID NOT NULL REFERENCES users(id),
    decision        TEXT NOT NULL CHECK (decision IN ('approved','rejected','returned')),
    note            TEXT NOT NULL DEFAULT '',
    reviewed_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE review_submissions ADD CONSTRAINT uq_review_submission_document_tenant
    UNIQUE (id, document_id, tenant_id);
ALTER TABLE review_submissions ADD CONSTRAINT fk_review_submissions_document_tenant
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE review_decisions ADD COLUMN approved_content_revision INTEGER;
ALTER TABLE review_decisions ADD CONSTRAINT fk_review_decisions_document_tenant
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE review_decisions ADD CONSTRAINT fk_review_decisions_submission_consistency
    FOREIGN KEY (submission_id, document_id, tenant_id)
    REFERENCES review_submissions(id, document_id, tenant_id) ON DELETE RESTRICT;

CREATE TABLE IF NOT EXISTS document_comments (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id   UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    author_id     UUID NOT NULL REFERENCES users(id),
    comment       TEXT NOT NULL CHECK (length(trim(comment)) > 0),
    page_number   INTEGER CHECK (page_number IS NULL OR page_number >= 1),
    field_key     TEXT,
    resolved_at   TIMESTAMPTZ,
    resolved_by   UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS supplier_contacts (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_id          UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    contact_name       TEXT NOT NULL,
    email              TEXT,
    phone              TEXT,
    role               TEXT,
    notes              TEXT NOT NULL DEFAULT '',
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_tags (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    color       TEXT NOT NULL DEFAULT '#64748b',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, name)
);

CREATE TABLE IF NOT EXISTS document_tag_links (
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tag_id      UUID NOT NULL REFERENCES document_tags(id) ON DELETE CASCADE,
    created_by  UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, tag_id)
);

CREATE TABLE IF NOT EXISTS saved_filters (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    created_by  UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    resource    TEXT NOT NULL CHECK (resource IN ('documents', 'exceptions', 'records')),
    definition  JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(definition) = 'object'),
    is_shared   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS notifications (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id    UUID REFERENCES tenants(id) ON DELETE CASCADE,
    user_id      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type         TEXT NOT NULL,
    title        TEXT NOT NULL,
    message      TEXT NOT NULL,
    resource     TEXT,
    read_at      TIMESTAMPTZ,
    scheduled_at TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS review_reminders (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id   UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    assigned_to   UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    remind_at     TIMESTAMPTZ NOT NULL,
    sent_at       TIMESTAMPTZ,
    created_by    UUID NOT NULL REFERENCES users(id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS export_history (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    requested_by  UUID NOT NULL REFERENCES users(id),
    resource      TEXT NOT NULL CHECK (resource IN ('records', 'documents', 'exceptions')),
    filters       JSONB NOT NULL DEFAULT '{}'::jsonb,
    format        TEXT NOT NULL DEFAULT 'csv' CHECK (format IN ('csv', 'json', 'xlsx')),
    row_count     INTEGER NOT NULL DEFAULT 0 CHECK (row_count >= 0),
    status        TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('queued', 'completed', 'failed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS document_versions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL CHECK (version_number >= 1),
    storage_path    TEXT NOT NULL,
    file_hash_sha256 TEXT NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    created_by      UUID NOT NULL REFERENCES users(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, version_number),
    UNIQUE (document_id, file_hash_sha256)
);

CREATE INDEX IF NOT EXISTS idx_batches_tenant_status ON document_batches(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_batch_documents_document ON batch_documents(document_id);
CREATE INDEX IF NOT EXISTS idx_review_submissions_document ON review_submissions(document_id, created_at);
CREATE INDEX IF NOT EXISTS idx_comments_document ON document_comments(document_id, created_at);
CREATE INDEX IF NOT EXISTS idx_supplier_contacts_vendor ON supplier_contacts(vendor_id);
CREATE INDEX IF NOT EXISTS idx_tag_links_document ON document_tag_links(document_id);
CREATE INDEX IF NOT EXISTS idx_saved_filters_user ON saved_filters(created_by, resource);
CREATE INDEX IF NOT EXISTS idx_notifications_user_unread ON notifications(user_id, read_at, created_at);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON review_reminders(remind_at) WHERE sent_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_export_history_tenant ON export_history(tenant_id, created_at);
CREATE INDEX IF NOT EXISTS idx_document_versions_document ON document_versions(document_id, version_number);

-- ---------------------------------------------------------------------------
-- Integrity constraints and derived workflow state
-- ---------------------------------------------------------------------------
ALTER TABLE users ADD CONSTRAINT uq_users_id_tenant UNIQUE (id, tenant_id);
ALTER TABLE document_batches ADD CONSTRAINT uq_document_batches_id_tenant UNIQUE (id, tenant_id);
ALTER TABLE batch_documents ADD CONSTRAINT fk_batch_documents_batch_tenant
    FOREIGN KEY (batch_id, tenant_id) REFERENCES document_batches(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE batch_documents ADD CONSTRAINT fk_batch_documents_document_tenant
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE review_submissions ADD CONSTRAINT fk_review_submissions_submitter_tenant
    FOREIGN KEY (submitted_by, tenant_id) REFERENCES users(id, tenant_id);
ALTER TABLE review_decisions ADD CONSTRAINT fk_review_decisions_reviewer_tenant
    FOREIGN KEY (reviewed_by, tenant_id) REFERENCES users(id, tenant_id);
ALTER TABLE document_comments ADD CONSTRAINT fk_document_comments_author_tenant
    FOREIGN KEY (author_id, tenant_id) REFERENCES users(id, tenant_id);
ALTER TABLE supplier_contacts ADD CONSTRAINT fk_supplier_contacts_vendor_tenant
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE CASCADE;

ALTER TABLE standardised_records ADD COLUMN is_current BOOLEAN NOT NULL DEFAULT TRUE;
CREATE UNIQUE INDEX uq_standardised_records_current
    ON standardised_records(document_id) WHERE is_current;
ALTER TABLE standardised_records ADD CONSTRAINT fk_records_document_tenant
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE standardised_records ADD CONSTRAINT fk_records_creator_tenant
    FOREIGN KEY (created_by, tenant_id) REFERENCES users(id, tenant_id);

CREATE OR REPLACE FUNCTION require_approved_review_for_record() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM review_decisions
        WHERE document_id = NEW.document_id
          AND tenant_id = NEW.tenant_id
          AND decision = 'approved'
          AND approved_content_revision = (SELECT content_revision FROM documents WHERE id = NEW.document_id AND tenant_id = NEW.tenant_id)
    ) THEN
        RAISE EXCEPTION 'A document must have an approved review decision before standardisation.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_standardised_record_requires_approval
    BEFORE INSERT ON standardised_records
    FOR EACH ROW EXECUTE FUNCTION require_approved_review_for_record();

CREATE OR REPLACE FUNCTION record_document_status_change() RETURNS trigger AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status THEN
        INSERT INTO document_status_history(document_id, tenant_id, old_status, new_status, changed_by, reason)
        VALUES (NEW.id, NEW.tenant_id, OLD.status, NEW.status,
                NULLIF(current_setting('app.user_id', true), '')::uuid,
                COALESCE(current_setting('app.status_reason', true), ''));
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- The line_items row is the authoritative current value; line_item_corrections is append-only history.
CREATE OR REPLACE VIEW current_line_items AS
SELECT li.id, li.document_id, li.extraction_id, li.line_number,
       COALESCE(c.description, li.description) AS description,
       COALESCE(CASE WHEN c.quantity ~ '^-?[0-9]+(\.[0-9]+)?$' THEN c.quantity::numeric END, li.quantity) AS quantity,
       COALESCE(CASE WHEN c.unit_price ~ '^-?[0-9]+(\.[0-9]+)?$' THEN c.unit_price::numeric END, li.unit_price) AS unit_price,
       COALESCE(CASE WHEN c.amount ~ '^-?[0-9]+(\.[0-9]+)?$' THEN c.amount::numeric END, li.amount) AS amount,
       li.field_states, li.evidence, li.candidates
FROM line_items li
LEFT JOIN LATERAL (
    SELECT
      (SELECT new_value FROM line_item_corrections WHERE line_item_id=li.id AND field_key='description' ORDER BY corrected_at DESC LIMIT 1) AS description,
      (SELECT new_value FROM line_item_corrections WHERE line_item_id=li.id AND field_key='quantity' ORDER BY corrected_at DESC LIMIT 1) AS quantity,
      (SELECT new_value FROM line_item_corrections WHERE line_item_id=li.id AND field_key='unit_price' ORDER BY corrected_at DESC LIMIT 1) AS unit_price,
      (SELECT new_value FROM line_item_corrections WHERE line_item_id=li.id AND field_key='amount' ORDER BY corrected_at DESC LIMIT 1) AS amount
) c ON true;

-- ---------------------------------------------------------------------------
-- Role-specific administration and review controls
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS permission_catalog (
    permission_key TEXT PRIMARY KEY,
    description    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role           TEXT NOT NULL CHECK (role IN ('super_admin', 'local_admin', 'accountant')),
    permission_key TEXT NOT NULL REFERENCES permission_catalog(permission_key) ON DELETE CASCADE,
    granted_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (role, permission_key)
);

CREATE TABLE IF NOT EXISTS user_permissions (
    user_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission_key TEXT NOT NULL REFERENCES permission_catalog(permission_key) ON DELETE CASCADE,
    granted        BOOLEAN NOT NULL DEFAULT TRUE,
    granted_by     UUID REFERENCES users(id) ON DELETE SET NULL,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, permission_key)
);

-- ---------------------------------------------------------------------------
-- Persisted workspace navigation
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS workspace_modules (
    module_key      TEXT PRIMARY KEY,
    role            TEXT NOT NULL CHECK (role IN ('super_admin', 'local_admin', 'accountant')),
    section         TEXT NOT NULL,
    label           TEXT NOT NULL,
    route           TEXT NOT NULL,
    icon_key        TEXT NOT NULL DEFAULT 'folder',
    sort_order      INTEGER NOT NULL DEFAULT 0,
    enabled         BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (role, section, label)
);

CREATE INDEX IF NOT EXISTS idx_workspace_modules_role_order
    ON workspace_modules(role, sort_order, label);

CREATE TABLE IF NOT EXISTS platform_notifications (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    notification_type TEXT NOT NULL,
    severity      TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'critical')),
    title         TEXT NOT NULL,
    message       TEXT NOT NULL,
    created_by    UUID REFERENCES users(id) ON DELETE SET NULL,
    acknowledged_at TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS backup_runs (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    requested_by   UUID REFERENCES users(id) ON DELETE SET NULL,
    backup_type    TEXT NOT NULL CHECK (backup_type IN ('database', 'documents', 'full')),
    status         TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    storage_ref    TEXT,
    checksum       TEXT,
    error_message  TEXT,
    started_at     TIMESTAMPTZ,
    completed_at   TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workload_assignments (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id   UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    assigned_to   UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assigned_by   UUID NOT NULL REFERENCES users(id),
    priority      TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    due_at        TIMESTAMPTZ,
    completed_at  TIMESTAMPTZ,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id)
);

CREATE TABLE IF NOT EXISTS document_status_history (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id  UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id    UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    old_status   TEXT,
    new_status   TEXT NOT NULL,
    changed_by   UUID REFERENCES users(id) ON DELETE SET NULL,
    reason       TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TRIGGER trg_documents_status_history
    AFTER UPDATE OF status ON documents
    FOR EACH ROW EXECUTE FUNCTION record_document_status_change();

CREATE TABLE IF NOT EXISTS supplier_matches (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id    UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    vendor_id      UUID REFERENCES vendors(id) ON DELETE SET NULL,
    candidate_name TEXT NOT NULL,
    confidence     NUMERIC(4,3) CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    source         TEXT NOT NULL CHECK (source IN ('ai', 'rule', 'manual')),
    decision       TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending', 'accepted', 'rejected')),
    decided_by     UUID REFERENCES users(id) ON DELETE SET NULL,
    decided_at     TIMESTAMPTZ,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE supplier_matches
    ADD CONSTRAINT fk_supplier_matches_document_tenant
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE CASCADE;
ALTER TABLE supplier_matches
    ADD CONSTRAINT fk_supplier_matches_vendor_tenant
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE RESTRICT;

INSERT INTO permission_catalog(permission_key, description) VALUES
    ('dashboard.view', 'View the accountant workspace dashboard'),
    ('platform.monitoring', 'View platform health, workload and processing metrics'),
    ('platform.permissions', 'Manage granular user permissions'),
    ('platform.notifications', 'Create and acknowledge administrative notifications'),
    ('platform.backups', 'Request and review backup and recovery runs'),
    ('team.workload', 'Assign and manage team document workload'),
    ('documents.approve', 'Approve or return documents for correction'),
    ('suppliers.manage', 'Manage suppliers and supplier contacts'),
    ('documents.tag', 'Create and apply document tags'),
    ('documents.inbox', 'View and filter the document inbox'),
    ('documents.batch_upload', 'Create and process document batches'),
    ('documents.upload', 'Upload documents for processing'),
    ('documents.download', 'Download documents assigned to the user'),
    ('documents.history', 'View document status and version history'),
    ('documents.review', 'Review evidence and extracted fields'),
    ('documents.submit_approval', 'Submit reviewed documents for approval'),
    ('documents.comment', 'Add and resolve document comments'),
    ('processing.view', 'View processing and failed processing queues'),
    ('processing.validate', 'Validate documents in the processing queue'),
    ('processing.retry', 'Retry failed document processing'),
    ('exceptions.view', 'View assigned document exceptions'),
    ('exceptions.resolve', 'Resolve assigned document exceptions'),
    ('contacts.view', 'View customers and suppliers'),
    ('records.view', 'View standardised accounting records'),
    ('records.export', 'Export standardised accounting records'),
    ('reports.view', 'View tenant processing, validation and review reports'),
    ('exports.create', 'Create tenant-scoped exports'),
    ('audit.view', 'View tenant-scoped audit history'),
    ('notifications.view', 'View personal workspace notifications'),
    ('notifications.update', 'Mark personal notifications as read'),
    ('settings.view', 'View personal workspace settings'),
    ('settings.update', 'Update personal workspace settings'),
    ('suppliers.match', 'Accept or reject supplier matches')
ON CONFLICT (permission_key) DO NOTHING;

INSERT INTO role_permissions(role, permission_key)
SELECT 'super_admin', permission_key FROM permission_catalog
WHERE permission_key LIKE 'platform.%'
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions(role, permission_key)
SELECT 'local_admin', permission_key FROM permission_catalog
WHERE permission_key NOT LIKE 'platform.%'
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions(role, permission_key)
SELECT 'accountant', permission_key FROM permission_catalog
WHERE permission_key IN (
    'dashboard.view',
    'documents.inbox', 'documents.upload', 'documents.download', 'documents.history',
    'documents.review', 'documents.submit_approval', 'documents.comment',
    'processing.view', 'processing.validate', 'processing.retry',
    'exceptions.view', 'exceptions.resolve',
    'contacts.view', 'suppliers.match',
    'records.view', 'records.export',
    'reports.view', 'exports.create',
    'audit.view',
    'notifications.view', 'notifications.update',
    'settings.view', 'settings.update'
)
ON CONFLICT DO NOTHING;

CREATE INDEX IF NOT EXISTS idx_user_permissions_user ON user_permissions(user_id, granted);
CREATE INDEX IF NOT EXISTS idx_platform_notifications_unread ON platform_notifications(acknowledged_at, created_at);
CREATE INDEX IF NOT EXISTS idx_backup_runs_status ON backup_runs(status, created_at);
CREATE INDEX IF NOT EXISTS idx_workload_tenant_assignee ON workload_assignments(tenant_id, assigned_to, completed_at);
CREATE INDEX IF NOT EXISTS idx_document_status_history_document ON document_status_history(document_id, created_at);
CREATE INDEX IF NOT EXISTS idx_supplier_matches_document ON supplier_matches(document_id, decision);

-- AI supplier memory: only human-approved corrections may create or update a rule.
CREATE TABLE IF NOT EXISTS ai_supplier_memory (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    observed_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    vendor_id UUID NOT NULL REFERENCES vendors(id) ON DELETE CASCADE,
    approved_count INTEGER NOT NULL DEFAULT 1 CHECK (approved_count > 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
    source_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    last_approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_approved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, normalized_name)
);
CREATE INDEX IF NOT EXISTS idx_ai_supplier_memory_vendor
    ON ai_supplier_memory (tenant_id, vendor_id, status);
CREATE INDEX IF NOT EXISTS idx_customer_matches_document ON customer_matches(document_id, decision);
CREATE INDEX IF NOT EXISTS idx_customers_tenant ON customers(tenant_id, customer_name);
CREATE INDEX IF NOT EXISTS idx_line_item_corrections_item ON line_item_corrections(line_item_id, corrected_at);
CREATE INDEX IF NOT EXISTS idx_record_amendments_original ON record_amendments(original_record_id, created_at);
CREATE INDEX IF NOT EXISTS idx_review_decisions_document ON review_decisions(document_id, reviewed_at);

-- ============================================================================
-- P1 tables: chart of accounts and coding, purchase order match review, bank import and reconciliation,
-- and classification of bank rows. The same SQL is in database/migrations/005 to 008 for databases that already exist.
-- Everything below is safe to run twice.
-- ============================================================================

-- 005_p1_coa_cost_centres_coding.sql
-- Chart of accounts, cost centres and accountant coding decisions (roadmap gate G4).
-- Every row belongs to one company, enforced by composite keys (id, tenant_id).
-- A confirmed account is not a journal entry; nothing here posts to a ledger.
-- Decisions are append only, and are refused if the approved record changed since the review.
-- Suggestions are candidates; only a person's decision confirms an account.

-- Lets other tables prove that a record belongs to the same company.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_standardised_records_id_tenant') THEN
        ALTER TABLE standardised_records ADD CONSTRAINT uq_standardised_records_id_tenant UNIQUE (id, tenant_id);
    END IF;
END $$;

-- ---------------------------------------------------------------- chart of accounts
CREATE TABLE IF NOT EXISTS coa_accounts (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code           TEXT NOT NULL CHECK (btrim(code) <> ''),
    name           TEXT NOT NULL CHECK (btrim(name) <> ''),
    account_class  TEXT NOT NULL CHECK (account_class IN ('asset', 'liability', 'equity', 'revenue', 'cogs', 'expense')),
    parent_id      UUID,
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    policy_version TEXT NOT NULL DEFAULT 'v1',
    created_by     UUID,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code),
    UNIQUE (id, tenant_id),
    CHECK (parent_id IS NULL OR parent_id <> id),
    FOREIGN KEY (parent_id, tenant_id) REFERENCES coa_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (created_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS cost_centres (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code       TEXT NOT NULL CHECK (btrim(code) <> ''),
    name       TEXT NOT NULL CHECK (btrim(name) <> ''),
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (created_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

-- A child account keeps its parent's class, and the hierarchy cannot loop.
CREATE OR REPLACE FUNCTION coa_hierarchy_guard() RETURNS trigger AS $$
DECLARE
    parent_class TEXT;
BEGIN
    IF NEW.parent_id IS NULL THEN
        RETURN NEW;
    END IF;
    SELECT account_class INTO parent_class
    FROM coa_accounts WHERE id = NEW.parent_id AND tenant_id = NEW.tenant_id;
    IF parent_class IS NULL THEN
        RAISE EXCEPTION 'The parent account does not exist in this company.';
    END IF;
    IF parent_class <> NEW.account_class THEN
        RAISE EXCEPTION 'An account must have the same class as its parent.';
    END IF;
    IF TG_OP = 'UPDATE' THEN
        IF EXISTS (
            WITH RECURSIVE chain(id, parent_id) AS (
                SELECT a.id, a.parent_id FROM coa_accounts a WHERE a.id = NEW.parent_id
                UNION
                SELECT a.id, a.parent_id FROM coa_accounts a JOIN chain c ON a.id = c.parent_id
            )
            SELECT 1 FROM chain WHERE id = NEW.id
        ) THEN
            RAISE EXCEPTION 'An account cannot be its own ancestor.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_coa_hierarchy ON coa_accounts;
CREATE TRIGGER trg_coa_hierarchy
    BEFORE INSERT OR UPDATE OF parent_id, account_class ON coa_accounts
    FOR EACH ROW EXECUTE FUNCTION coa_hierarchy_guard();

-- Shared by every history table in the P1 migrations.
CREATE OR REPLACE FUNCTION p1_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'This history is append only. Add a new decision instead.';
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------- coding suggestions
CREATE TABLE IF NOT EXISTS coding_suggestions (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id                UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    record_id                UUID NOT NULL,
    line_item_id             UUID REFERENCES line_items(id) ON DELETE RESTRICT,
    candidate_coa_id         UUID,
    candidate_cost_centre_id UUID,
    evidence                 JSONB NOT NULL DEFAULT '[]'::jsonb,
    method                   TEXT NOT NULL CHECK (method IN ('rule', 'vendor_history', 'semantic_match', 'model_candidate')),
    rule_version             TEXT NOT NULL CHECK (btrim(rule_version) <> ''),
    status                   TEXT NOT NULL DEFAULT 'suggested'
                             CHECK (status IN ('suggested', 'accepted', 'overridden', 'rejected', 'superseded')),
    created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    CHECK (candidate_coa_id IS NOT NULL OR candidate_cost_centre_id IS NOT NULL),
    FOREIGN KEY (record_id, tenant_id) REFERENCES standardised_records(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (candidate_coa_id, tenant_id) REFERENCES coa_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (candidate_cost_centre_id, tenant_id) REFERENCES cost_centres(id, tenant_id) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION coding_suggestion_guard() RETURNS trigger AS $$
BEGIN
    IF NEW.candidate_coa_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM coa_accounts
        WHERE id = NEW.candidate_coa_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The suggested account is inactive.';
    END IF;
    IF NEW.candidate_cost_centre_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM cost_centres
        WHERE id = NEW.candidate_cost_centre_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The suggested cost centre is inactive.';
    END IF;
    IF NEW.line_item_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM line_items li
        JOIN standardised_records r ON r.document_id = li.document_id
        WHERE li.id = NEW.line_item_id AND r.id = NEW.record_id AND r.tenant_id = NEW.tenant_id) THEN
        RAISE EXCEPTION 'The line item does not belong to this record.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_coding_suggestion_guard ON coding_suggestions;
CREATE TRIGGER trg_coding_suggestion_guard
    BEFORE INSERT ON coding_suggestions
    FOR EACH ROW EXECUTE FUNCTION coding_suggestion_guard();

-- ---------------------------------------------------------------- coding decisions
CREATE TABLE IF NOT EXISTS coding_decisions (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    record_id      UUID NOT NULL,
    source_revision INTEGER NOT NULL CHECK (source_revision >= 1),
    line_item_id   UUID REFERENCES line_items(id) ON DELETE RESTRICT,
    suggestion_id  UUID,
    account_id     UUID NOT NULL,
    cost_centre_id UUID,
    user_id        UUID NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('accepted', 'overridden', 'manual')),
    reason         TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    CONSTRAINT ck_coding_reason CHECK (decision = 'accepted' OR (reason IS NOT NULL AND btrim(reason) <> '')),
    CONSTRAINT ck_coding_suggestion CHECK (decision = 'manual' OR suggestion_id IS NOT NULL),
    FOREIGN KEY (record_id, tenant_id) REFERENCES standardised_records(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (suggestion_id, tenant_id) REFERENCES coding_suggestions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, tenant_id) REFERENCES coa_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (cost_centre_id, tenant_id) REFERENCES cost_centres(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (user_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION coding_decision_guard() RETURNS trigger AS $$
DECLARE
    rec_revision INTEGER;
    rec_current  BOOLEAN;
    sug_record   UUID;
BEGIN
    SELECT revision_number, is_current INTO rec_revision, rec_current
    FROM standardised_records WHERE id = NEW.record_id AND tenant_id = NEW.tenant_id;
    IF rec_revision IS NULL THEN
        RAISE EXCEPTION 'The record does not exist in this company.';
    END IF;
    IF NOT rec_current OR rec_revision <> NEW.source_revision THEN
        RAISE EXCEPTION 'The record changed since it was reviewed.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM coa_accounts
                   WHERE id = NEW.account_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The chosen account is inactive.';
    END IF;
    IF NEW.cost_centre_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM cost_centres
        WHERE id = NEW.cost_centre_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The chosen cost centre is inactive.';
    END IF;
    IF NEW.line_item_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM line_items li
        JOIN standardised_records r ON r.document_id = li.document_id
        WHERE li.id = NEW.line_item_id AND r.id = NEW.record_id AND r.tenant_id = NEW.tenant_id) THEN
        RAISE EXCEPTION 'The line item does not belong to this record.';
    END IF;
    IF NEW.suggestion_id IS NOT NULL THEN
        SELECT record_id INTO sug_record
        FROM coding_suggestions WHERE id = NEW.suggestion_id AND tenant_id = NEW.tenant_id;
        IF sug_record IS DISTINCT FROM NEW.record_id THEN
            RAISE EXCEPTION 'The suggestion belongs to a different record.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION coding_decision_apply() RETURNS trigger AS $$
BEGIN
    IF NEW.suggestion_id IS NOT NULL THEN
        UPDATE coding_suggestions
        SET status = CASE WHEN NEW.decision = 'accepted' THEN 'accepted' ELSE 'overridden' END
        WHERE id = NEW.suggestion_id AND tenant_id = NEW.tenant_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_coding_decision_guard ON coding_decisions;
CREATE TRIGGER trg_coding_decision_guard
    BEFORE INSERT ON coding_decisions
    FOR EACH ROW EXECUTE FUNCTION coding_decision_guard();

DROP TRIGGER IF EXISTS trg_coding_decision_apply ON coding_decisions;
CREATE TRIGGER trg_coding_decision_apply
    AFTER INSERT ON coding_decisions
    FOR EACH ROW EXECUTE FUNCTION coding_decision_apply();

DROP TRIGGER IF EXISTS trg_coding_decisions_append_only ON coding_decisions;
CREATE TRIGGER trg_coding_decisions_append_only
    BEFORE UPDATE OR DELETE ON coding_decisions
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

-- The latest decision for each record (and line item). This is what the screens read.
CREATE OR REPLACE VIEW current_coding_decisions AS
SELECT DISTINCT ON (record_id, COALESCE(line_item_id, '00000000-0000-0000-0000-000000000000'::uuid))
       id, tenant_id, record_id, source_revision, line_item_id, suggestion_id,
       account_id, cost_centre_id, user_id, decision, reason, created_at
FROM coding_decisions
ORDER BY record_id, COALESCE(line_item_id, '00000000-0000-0000-0000-000000000000'::uuid), created_at DESC, id DESC;

CREATE INDEX IF NOT EXISTS idx_coa_accounts_active ON coa_accounts (tenant_id, is_active, code);
CREATE INDEX IF NOT EXISTS idx_coding_suggestions_record ON coding_suggestions (tenant_id, record_id, status);
CREATE INDEX IF NOT EXISTS idx_coding_decisions_record ON coding_decisions (tenant_id, record_id, created_at);

-- 006_p1_po_match_review.sql
-- Purchase order matching: proposals made by the matching rules and the reviewer's decision (roadmap gate G5).
-- purchase_orders and purchase_order_lines already exist; this adds the two review tables and two columns.
-- PO-only data is not stored in document_reconciliations, which links documents to documents.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_purchase_orders_id_tenant') THEN
        ALTER TABLE purchase_orders ADD CONSTRAINT uq_purchase_orders_id_tenant UNIQUE (id, tenant_id);
    END IF;
END $$;

-- Hash of the imported file, and a revision number that rises when the order is re-imported.
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS source_hash TEXT
    CHECK (source_hash IS NULL OR source_hash ~ '^[0-9a-f]{64}$');
ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1);

CREATE TABLE IF NOT EXISTS po_match_proposals (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id     UUID NOT NULL,
    po_id           UUID NOT NULL,
    item_alignments JSONB NOT NULL DEFAULT '[]'::jsonb,
    discrepancies   JSONB NOT NULL DEFAULT '[]'::jsonb,
    method          TEXT NOT NULL CHECK (method IN ('rule', 'semantic_match', 'model_candidate')),
    status          TEXT NOT NULL DEFAULT 'proposed'
                    CHECK (status IN ('proposed', 'approved', 'rejected', 'overridden', 'superseded')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (po_id, tenant_id) REFERENCES purchase_orders(id, tenant_id) ON DELETE RESTRICT
);

-- One open proposal for the same document and order.
CREATE UNIQUE INDEX IF NOT EXISTS uq_po_match_open
    ON po_match_proposals (tenant_id, document_id, po_id) WHERE status = 'proposed';

CREATE TABLE IF NOT EXISTS po_match_decisions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    proposal_id UUID NOT NULL,
    decision    TEXT NOT NULL CHECK (decision IN ('approved', 'rejected', 'overridden')),
    reviewer_id UUID NOT NULL,
    reason      TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_po_decision_reason CHECK (decision = 'approved' OR (reason IS NOT NULL AND btrim(reason) <> '')),
    FOREIGN KEY (proposal_id, tenant_id) REFERENCES po_match_proposals(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (reviewer_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

-- A proposal's content is evidence. Only its status can change.
CREATE OR REPLACE FUNCTION po_proposal_guard() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'status') <> (to_jsonb(OLD) - 'status') THEN
        RAISE EXCEPTION 'A match proposal cannot be edited. Only its status can change.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_po_proposal_guard ON po_match_proposals;
CREATE TRIGGER trg_po_proposal_guard
    BEFORE UPDATE ON po_match_proposals
    FOR EACH ROW EXECUTE FUNCTION po_proposal_guard();

-- A proposal can be decided once.
CREATE OR REPLACE FUNCTION po_decision_guard() RETURNS trigger AS $$
DECLARE
    proposal_status TEXT;
BEGIN
    SELECT status INTO proposal_status
    FROM po_match_proposals WHERE id = NEW.proposal_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF proposal_status IS NULL THEN
        RAISE EXCEPTION 'The proposal does not exist in this company.';
    END IF;
    IF proposal_status <> 'proposed' THEN
        RAISE EXCEPTION 'This proposal has already been decided.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION po_decision_apply() RETURNS trigger AS $$
BEGIN
    UPDATE po_match_proposals SET status = NEW.decision
    WHERE id = NEW.proposal_id AND tenant_id = NEW.tenant_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_po_decision_guard ON po_match_decisions;
CREATE TRIGGER trg_po_decision_guard
    BEFORE INSERT ON po_match_decisions
    FOR EACH ROW EXECUTE FUNCTION po_decision_guard();

DROP TRIGGER IF EXISTS trg_po_decision_apply ON po_match_decisions;
CREATE TRIGGER trg_po_decision_apply
    AFTER INSERT ON po_match_decisions
    FOR EACH ROW EXECUTE FUNCTION po_decision_apply();

DROP TRIGGER IF EXISTS trg_po_decisions_append_only ON po_match_decisions;
CREATE TRIGGER trg_po_decisions_append_only
    BEFORE UPDATE OR DELETE ON po_match_decisions
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

CREATE INDEX IF NOT EXISTS idx_po_match_proposals_document ON po_match_proposals (tenant_id, document_id, status);
CREATE INDEX IF NOT EXISTS idx_po_match_decisions_proposal ON po_match_decisions (proposal_id, created_at);

-- 007_p1_bank_import_reconciliation.sql
-- Bank statement import (CSV/Excel/PDF), Money In / Money Out and reconciliation (roadmap gate G6).
-- Money Out is a bank debit and Money In is a bank credit; the direction must agree with the amount columns.
-- Unclear rows are stored as needs_review and can never be matched.
-- A bank row is evidence: once imported, only its status can change.
-- A match is one to one, same currency, exact amount. Reversing a match is a new audited decision.
-- Confirming a match pays nothing and posts nothing; only an anonymised bank reference is stored.

-- ---------------------------------------------------------------- imports
CREATE TABLE IF NOT EXISTS bank_imports (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id               UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_bank_account_ref TEXT NOT NULL CHECK (btrim(source_bank_account_ref) <> ''),
    source_hash             TEXT NOT NULL CHECK (source_hash ~ '^[0-9a-f]{64}$'),
    input_format            TEXT NOT NULL CHECK (input_format IN ('csv', 'xlsx', 'pdf')),
    mapping_version         TEXT NOT NULL CHECK (btrim(mapping_version) <> ''),
    imported_by             UUID NOT NULL,
    imported_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    row_count               INTEGER NOT NULL DEFAULT 0 CHECK (row_count >= 0),
    status                  TEXT NOT NULL DEFAULT 'previewed'
                            CHECK (status IN ('previewed', 'confirmed', 'failed', 'reverted')),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (imported_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

-- The same file cannot be imported twice while an earlier import of it is still open.
CREATE UNIQUE INDEX IF NOT EXISTS uq_bank_imports_open_file
    ON bank_imports (tenant_id, source_hash) WHERE status IN ('previewed', 'confirmed');

-- ---------------------------------------------------------------- normalised rows
CREATE TABLE IF NOT EXISTS bank_transactions (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id             UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    import_id             UUID NOT NULL,
    source_row            INTEGER NOT NULL CHECK (source_row >= 1),
    posted_date           DATE,
    value_date            DATE,
    description           TEXT NOT NULL DEFAULT '',
    reference             TEXT,
    debit_decimal         NUMERIC(14,2) CHECK (debit_decimal IS NULL OR debit_decimal >= 0),
    credit_decimal        NUMERIC(14,2) CHECK (credit_decimal IS NULL OR credit_decimal >= 0),
    signed_amount_decimal NUMERIC(14,2),
    direction             TEXT CHECK (direction IN ('money_in', 'money_out')),
    currency              CHAR(3) CHECK (currency IS NULL OR currency = upper(currency)),
    -- Built by the importer: a sha256 of the company, bank reference, date, amount, description and a
    -- counter for repeated identical rows on one day. It stops overlapping statements from loading a row twice.
    fingerprint           TEXT NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
    status                TEXT NOT NULL DEFAULT 'imported'
                          CHECK (status IN ('imported', 'needs_review', 'proposed', 'matched', 'ignored')),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    UNIQUE (tenant_id, fingerprint),
    UNIQUE (import_id, source_row),
    CONSTRAINT ck_bank_direction CHECK (
        (direction IS NULL AND status IN ('needs_review', 'ignored'))
        OR (direction = 'money_out' AND debit_decimal IS NOT NULL AND debit_decimal > 0
            AND credit_decimal IS NULL AND signed_amount_decimal = -debit_decimal)
        OR (direction = 'money_in' AND credit_decimal IS NOT NULL AND credit_decimal > 0
            AND debit_decimal IS NULL AND signed_amount_decimal = credit_decimal)
    ),
    FOREIGN KEY (import_id, tenant_id) REFERENCES bank_imports(id, tenant_id) ON DELETE RESTRICT
);

-- The anomaly is calculated once when an import is confirmed and kept beside the
-- bank row so later imports cannot change the explanation shown to a reviewer.
CREATE TABLE IF NOT EXISTS bank_transaction_anomalies (
    bank_transaction_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    import_id UUID NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('anomaly', 'normal', 'insufficient_baseline')),
    is_anomaly BOOLEAN NOT NULL,
    label TEXT NOT NULL,
    reason TEXT NOT NULL,
    amount NUMERIC(14,2) NOT NULL,
    currency CHAR(3) NOT NULL,
    baseline_median NUMERIC(14,2),
    upper_bound NUMERIC(14,2),
    baseline_count INTEGER NOT NULL DEFAULT 0 CHECK (baseline_count >= 0),
    anomaly_score NUMERIC(18,6),
    detector_version TEXT NOT NULL DEFAULT 'amount-v1',
    calculated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (bank_transaction_id, tenant_id),
    FOREIGN KEY (bank_transaction_id, tenant_id) REFERENCES bank_transactions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (import_id, tenant_id) REFERENCES bank_imports(id, tenant_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_bank_transaction_anomalies_tenant_status
    ON bank_transaction_anomalies (tenant_id, status, calculated_at);

-- A bank row is evidence: only its status may change, and a row in a match cannot be deleted.
CREATE OR REPLACE FUNCTION bank_transaction_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('proposed', 'matched') THEN
            RAISE EXCEPTION 'A bank row that is part of a match cannot be deleted.';
        END IF;
        RETURN OLD;
    END IF;
    IF (to_jsonb(NEW) - 'status') <> (to_jsonb(OLD) - 'status') THEN
        RAISE EXCEPTION 'A bank row is evidence and cannot be edited. Only its status can change.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_transaction_guard ON bank_transactions;
CREATE TRIGGER trg_bank_transaction_guard
    BEFORE UPDATE OR DELETE ON bank_transactions
    FOR EACH ROW EXECUTE FUNCTION bank_transaction_guard();

-- ---------------------------------------------------------------- candidates
CREATE TABLE IF NOT EXISTS reconciliation_candidates (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id            UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    bank_transaction_id  UUID NOT NULL,
    record_id            UUID NOT NULL,
    reason_codes         JSONB NOT NULL DEFAULT '[]'::jsonb,
    score_components     JSONB NOT NULL DEFAULT '{}'::jsonb,
    amount_delta_decimal NUMERIC(14,2),
    date_delta_days      INTEGER,
    proposed_by          TEXT NOT NULL CHECK (proposed_by IN ('rules', 'semantic_match', 'accountant')),
    status               TEXT NOT NULL DEFAULT 'proposed'
                         CHECK (status IN ('proposed', 'confirmed', 'rejected', 'reversed', 'superseded')),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    UNIQUE (bank_transaction_id, record_id),
    FOREIGN KEY (bank_transaction_id, tenant_id) REFERENCES bank_transactions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (record_id, tenant_id) REFERENCES standardised_records(id, tenant_id) ON DELETE RESTRICT
);

-- One confirmed match per bank row and per record: this is what stops a double allocation.
CREATE UNIQUE INDEX IF NOT EXISTS uq_recon_confirmed_bank
    ON reconciliation_candidates (bank_transaction_id) WHERE status = 'confirmed';
CREATE UNIQUE INDEX IF NOT EXISTS uq_recon_confirmed_record
    ON reconciliation_candidates (record_id) WHERE status = 'confirmed';

CREATE OR REPLACE FUNCTION recon_candidate_guard() RETURNS trigger AS $$
DECLARE
    tx_status  TEXT;
    rec_current BOOLEAN;
BEGIN
    SELECT status INTO tx_status
    FROM bank_transactions WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id;
    IF tx_status IS NULL THEN
        RAISE EXCEPTION 'The bank row does not exist in this company.';
    END IF;
    IF tx_status NOT IN ('imported', 'proposed') THEN
        RAISE EXCEPTION 'This bank row cannot be matched in its current status.';
    END IF;
    SELECT is_current INTO rec_current
    FROM standardised_records WHERE id = NEW.record_id AND tenant_id = NEW.tenant_id;
    IF rec_current IS NULL OR NOT rec_current THEN
        RAISE EXCEPTION 'Only the current approved record can be matched.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION recon_candidate_after() RETURNS trigger AS $$
BEGIN
    UPDATE bank_transactions SET status = 'proposed'
    WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id AND status = 'imported';
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- A candidate's content is evidence. Only its status can change.
CREATE OR REPLACE FUNCTION recon_candidate_edit_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status = 'confirmed' THEN
            RAISE EXCEPTION 'A confirmed match cannot be deleted. Reverse it with a new decision.';
        END IF;
        RETURN OLD;
    END IF;
    IF (to_jsonb(NEW) - 'status') <> (to_jsonb(OLD) - 'status') THEN
        RAISE EXCEPTION 'A match candidate cannot be edited. Only its status can change.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_recon_candidate_guard ON reconciliation_candidates;
CREATE TRIGGER trg_recon_candidate_guard
    BEFORE INSERT ON reconciliation_candidates
    FOR EACH ROW EXECUTE FUNCTION recon_candidate_guard();

DROP TRIGGER IF EXISTS trg_recon_candidate_after ON reconciliation_candidates;
CREATE TRIGGER trg_recon_candidate_after
    AFTER INSERT ON reconciliation_candidates
    FOR EACH ROW EXECUTE FUNCTION recon_candidate_after();

DROP TRIGGER IF EXISTS trg_recon_candidate_edit_guard ON reconciliation_candidates;
CREATE TRIGGER trg_recon_candidate_edit_guard
    BEFORE UPDATE OR DELETE ON reconciliation_candidates
    FOR EACH ROW EXECUTE FUNCTION recon_candidate_edit_guard();

-- ---------------------------------------------------------------- decisions
CREATE TABLE IF NOT EXISTS reconciliation_decisions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    candidate_id      UUID NOT NULL,
    decision          TEXT NOT NULL CHECK (decision IN ('confirmed', 'rejected', 'reversed')),
    reviewer_id       UUID NOT NULL,
    reason            TEXT,
    confirmed_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    expected_revision INTEGER NOT NULL CHECK (expected_revision >= 1),
    UNIQUE (id, tenant_id),
    CONSTRAINT ck_recon_reason CHECK (decision = 'confirmed' OR (reason IS NOT NULL AND btrim(reason) <> '')),
    FOREIGN KEY (candidate_id, tenant_id) REFERENCES reconciliation_candidates(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (reviewer_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION recon_decision_check() RETURNS trigger AS $$
DECLARE
    c_row   reconciliation_candidates%ROWTYPE;
    tx_row  bank_transactions%ROWTYPE;
    rec_row standardised_records%ROWTYPE;
BEGIN
    SELECT * INTO c_row FROM reconciliation_candidates
    WHERE id = NEW.candidate_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'The match candidate does not exist in this company.';
    END IF;
    SELECT * INTO tx_row FROM bank_transactions WHERE id = c_row.bank_transaction_id FOR UPDATE;
    SELECT * INTO rec_row FROM standardised_records WHERE id = c_row.record_id;

    IF NEW.decision = 'reversed' THEN
        IF c_row.status <> 'confirmed' THEN
            RAISE EXCEPTION 'Only a confirmed match can be reversed.';
        END IF;
        RETURN NEW;
    END IF;

    IF c_row.status <> 'proposed' THEN
        RAISE EXCEPTION 'This match candidate has already been decided.';
    END IF;

    IF NEW.decision = 'confirmed' THEN
        IF tx_row.status NOT IN ('imported', 'proposed') THEN
            RAISE EXCEPTION 'This bank row cannot be matched in its current status.';
        END IF;
        IF tx_row.direction IS NULL OR tx_row.currency IS NULL OR tx_row.signed_amount_decimal IS NULL THEN
            RAISE EXCEPTION 'A bank row with a missing direction, currency or amount needs review first.';
        END IF;
        IF rec_row.currency IS NULL OR rec_row.currency <> tx_row.currency THEN
            RAISE EXCEPTION 'The bank row and the record must have the same currency.';
        END IF;
        IF rec_row.total_amount IS NULL OR abs(tx_row.signed_amount_decimal) <> rec_row.total_amount THEN
            RAISE EXCEPTION 'Only full amount matches can be confirmed.';
        END IF;
        IF NOT rec_row.is_current OR rec_row.revision_number <> NEW.expected_revision THEN
            RAISE EXCEPTION 'The record changed since it was reviewed.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION recon_decision_apply() RETURNS trigger AS $$
DECLARE
    tx_id  UUID;
    rec_id UUID;
BEGIN
    SELECT bank_transaction_id, record_id INTO tx_id, rec_id
    FROM reconciliation_candidates WHERE id = NEW.candidate_id;

    IF NEW.decision = 'confirmed' THEN
        UPDATE reconciliation_candidates SET status = 'confirmed' WHERE id = NEW.candidate_id;
        UPDATE bank_transactions SET status = 'matched' WHERE id = tx_id;
        UPDATE reconciliation_candidates SET status = 'superseded'
        WHERE tenant_id = NEW.tenant_id AND status = 'proposed' AND id <> NEW.candidate_id
          AND (bank_transaction_id = tx_id OR record_id = rec_id);
        UPDATE bank_transactions b SET status = 'imported'
        WHERE b.tenant_id = NEW.tenant_id AND b.status = 'proposed' AND b.id <> tx_id
          AND NOT EXISTS (SELECT 1 FROM reconciliation_candidates c
                          WHERE c.bank_transaction_id = b.id AND c.status = 'proposed');
    ELSIF NEW.decision = 'rejected' THEN
        UPDATE reconciliation_candidates SET status = 'rejected' WHERE id = NEW.candidate_id;
        UPDATE bank_transactions SET status = 'imported'
        WHERE id = tx_id AND status = 'proposed'
          AND NOT EXISTS (SELECT 1 FROM reconciliation_candidates
                          WHERE bank_transaction_id = tx_id AND status = 'proposed');
    ELSE
        UPDATE reconciliation_candidates SET status = 'reversed' WHERE id = NEW.candidate_id;
        UPDATE bank_transactions SET status = 'imported' WHERE id = tx_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_recon_decision_check ON reconciliation_decisions;
CREATE TRIGGER trg_recon_decision_check
    BEFORE INSERT ON reconciliation_decisions
    FOR EACH ROW EXECUTE FUNCTION recon_decision_check();

DROP TRIGGER IF EXISTS trg_recon_decision_apply ON reconciliation_decisions;
CREATE TRIGGER trg_recon_decision_apply
    AFTER INSERT ON reconciliation_decisions
    FOR EACH ROW EXECUTE FUNCTION recon_decision_apply();

DROP TRIGGER IF EXISTS trg_recon_decisions_append_only ON reconciliation_decisions;
CREATE TRIGGER trg_recon_decisions_append_only
    BEFORE UPDATE OR DELETE ON reconciliation_decisions
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

-- Bank rows that still need a person: not matched, and not ignored.
CREATE OR REPLACE VIEW unmatched_bank_transactions AS
SELECT id, tenant_id, import_id, source_row, posted_date, value_date, description, reference,
       debit_decimal, credit_decimal, signed_amount_decimal, direction, currency, status, created_at
FROM bank_transactions
WHERE status IN ('imported', 'needs_review', 'proposed');

CREATE INDEX IF NOT EXISTS idx_bank_transactions_status ON bank_transactions (tenant_id, status, posted_date);
CREATE INDEX IF NOT EXISTS idx_recon_candidates_status ON reconciliation_candidates (tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_recon_candidates_record ON reconciliation_candidates (record_id);
CREATE INDEX IF NOT EXISTS idx_recon_decisions_candidate ON reconciliation_decisions (candidate_id, confirmed_at);

-- 008_p1_bank_row_coding.sql
-- Classifies bank rows that have no invoice (bank charges, interest, owner top ups) with an account and optional cost centre.
-- A classification is not a journal entry or a payment.
-- Only an imported bank row can be classified. Decisions are append only; a 'cleared' decision with a reason undoes one.
-- A classified row cannot be matched until the classification is cleared.

-- ---------------------------------------------------------------- suggestions
CREATE TABLE IF NOT EXISTS bank_coding_suggestions (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id                UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    bank_transaction_id      UUID NOT NULL,
    candidate_coa_id         UUID,
    candidate_cost_centre_id UUID,
    evidence                 JSONB NOT NULL DEFAULT '[]'::jsonb,
    method                   TEXT NOT NULL CHECK (method IN ('rule', 'vendor_history', 'semantic_match', 'model_candidate')),
    rule_version             TEXT NOT NULL CHECK (btrim(rule_version) <> ''),
    status                   TEXT NOT NULL DEFAULT 'suggested'
                             CHECK (status IN ('suggested', 'accepted', 'overridden', 'rejected', 'superseded')),
    created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    CHECK (candidate_coa_id IS NOT NULL OR candidate_cost_centre_id IS NOT NULL),
    FOREIGN KEY (bank_transaction_id, tenant_id) REFERENCES bank_transactions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (candidate_coa_id, tenant_id) REFERENCES coa_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (candidate_cost_centre_id, tenant_id) REFERENCES cost_centres(id, tenant_id) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION bank_coding_suggestion_guard() RETURNS trigger AS $$
DECLARE
    tx_status TEXT;
BEGIN
    SELECT status INTO tx_status
    FROM bank_transactions WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id;
    IF tx_status IS NULL THEN
        RAISE EXCEPTION 'The bank row does not exist in this company.';
    END IF;
    IF tx_status NOT IN ('imported', 'proposed') THEN
        RAISE EXCEPTION 'This bank row cannot be classified in its current status.';
    END IF;
    IF NEW.candidate_coa_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM coa_accounts
        WHERE id = NEW.candidate_coa_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The suggested account is inactive.';
    END IF;
    IF NEW.candidate_cost_centre_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM cost_centres
        WHERE id = NEW.candidate_cost_centre_id AND tenant_id = NEW.tenant_id AND is_active) THEN
        RAISE EXCEPTION 'The suggested cost centre is inactive.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_coding_suggestion_guard ON bank_coding_suggestions;
CREATE TRIGGER trg_bank_coding_suggestion_guard
    BEFORE INSERT ON bank_coding_suggestions
    FOR EACH ROW EXECUTE FUNCTION bank_coding_suggestion_guard();

-- ---------------------------------------------------------------- decisions
CREATE TABLE IF NOT EXISTS bank_coding_decisions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id           UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    bank_transaction_id UUID NOT NULL,
    suggestion_id       UUID,
    account_id          UUID,
    cost_centre_id      UUID,
    user_id             UUID NOT NULL,
    decision            TEXT NOT NULL CHECK (decision IN ('accepted', 'overridden', 'manual', 'cleared')),
    reason              TEXT,
    -- clock_timestamp() so two decisions in one transaction still sort in the order they were saved.
    created_at          TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, tenant_id),
    CONSTRAINT ck_bank_coding_account CHECK (
        (decision = 'cleared' AND account_id IS NULL AND cost_centre_id IS NULL AND suggestion_id IS NULL)
        OR (decision <> 'cleared' AND account_id IS NOT NULL)
    ),
    CONSTRAINT ck_bank_coding_reason CHECK (decision = 'accepted' OR (reason IS NOT NULL AND btrim(reason) <> '')),
    CONSTRAINT ck_bank_coding_suggestion CHECK (decision IN ('manual', 'cleared') OR suggestion_id IS NOT NULL),
    FOREIGN KEY (bank_transaction_id, tenant_id) REFERENCES bank_transactions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (suggestion_id, tenant_id) REFERENCES bank_coding_suggestions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, tenant_id) REFERENCES coa_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (cost_centre_id, tenant_id) REFERENCES cost_centres(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (user_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT
);

CREATE OR REPLACE FUNCTION bank_coding_decision_guard() RETURNS trigger AS $$
DECLARE
    tx_status TEXT;
    sug_tx    UUID;
BEGIN
    SELECT status INTO tx_status
    FROM bank_transactions WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id;
    IF tx_status IS NULL THEN
        RAISE EXCEPTION 'The bank row does not exist in this company.';
    END IF;
    IF tx_status <> 'imported' THEN
        RAISE EXCEPTION 'Only an imported bank row without an open match can be classified.';
    END IF;
    IF NEW.decision <> 'cleared' THEN
        IF NOT EXISTS (SELECT 1 FROM coa_accounts
                       WHERE id = NEW.account_id AND tenant_id = NEW.tenant_id AND is_active) THEN
            RAISE EXCEPTION 'The chosen account is inactive.';
        END IF;
        IF NEW.cost_centre_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM cost_centres
            WHERE id = NEW.cost_centre_id AND tenant_id = NEW.tenant_id AND is_active) THEN
            RAISE EXCEPTION 'The chosen cost centre is inactive.';
        END IF;
    END IF;
    IF NEW.suggestion_id IS NOT NULL THEN
        SELECT bank_transaction_id INTO sug_tx
        FROM bank_coding_suggestions WHERE id = NEW.suggestion_id AND tenant_id = NEW.tenant_id;
        IF sug_tx IS DISTINCT FROM NEW.bank_transaction_id THEN
            RAISE EXCEPTION 'The suggestion belongs to a different bank row.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION bank_coding_decision_apply() RETURNS trigger AS $$
BEGIN
    IF NEW.suggestion_id IS NOT NULL THEN
        UPDATE bank_coding_suggestions
        SET status = CASE WHEN NEW.decision = 'accepted' THEN 'accepted' ELSE 'overridden' END
        WHERE id = NEW.suggestion_id AND tenant_id = NEW.tenant_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_coding_decision_guard ON bank_coding_decisions;
CREATE TRIGGER trg_bank_coding_decision_guard
    BEFORE INSERT ON bank_coding_decisions
    FOR EACH ROW EXECUTE FUNCTION bank_coding_decision_guard();

DROP TRIGGER IF EXISTS trg_bank_coding_decision_apply ON bank_coding_decisions;
CREATE TRIGGER trg_bank_coding_decision_apply
    AFTER INSERT ON bank_coding_decisions
    FOR EACH ROW EXECUTE FUNCTION bank_coding_decision_apply();

DROP TRIGGER IF EXISTS trg_bank_coding_decisions_append_only ON bank_coding_decisions;
CREATE TRIGGER trg_bank_coding_decisions_append_only
    BEFORE UPDATE OR DELETE ON bank_coding_decisions
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

-- ---------------------------------------------------------------- views
-- The current classification of each bank row. A row whose latest decision is 'cleared' has none.
CREATE OR REPLACE VIEW current_bank_coding AS
SELECT id, tenant_id, bank_transaction_id, suggestion_id, account_id, cost_centre_id, user_id, decision, reason, created_at
FROM (
    SELECT DISTINCT ON (bank_transaction_id)
           id, tenant_id, bank_transaction_id, suggestion_id, account_id, cost_centre_id, user_id, decision, reason, created_at
    FROM bank_coding_decisions
    ORDER BY bank_transaction_id, created_at DESC, id DESC
) latest
WHERE decision <> 'cleared';

-- Bank rows that still need a person: not matched, not ignored and not classified.
CREATE OR REPLACE VIEW unmatched_bank_transactions AS
SELECT b.id, b.tenant_id, b.import_id, b.source_row, b.posted_date, b.value_date, b.description, b.reference,
       b.debit_decimal, b.credit_decimal, b.signed_amount_decimal, b.direction, b.currency, b.status, b.created_at
FROM bank_transactions b
WHERE b.status IN ('imported', 'needs_review', 'proposed')
  AND NOT EXISTS (SELECT 1 FROM current_bank_coding c WHERE c.bank_transaction_id = b.id);

-- A classified bank row cannot be matched to a record until its classification is cleared.
-- This replaces the function from migration 007 with the same checks plus the new one.
CREATE OR REPLACE FUNCTION recon_candidate_guard() RETURNS trigger AS $$
DECLARE
    tx_status     TEXT;
    rec_current   BOOLEAN;
    last_decision TEXT;
BEGIN
    SELECT status INTO tx_status
    FROM bank_transactions WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id;
    IF tx_status IS NULL THEN
        RAISE EXCEPTION 'The bank row does not exist in this company.';
    END IF;
    IF tx_status NOT IN ('imported', 'proposed') THEN
        RAISE EXCEPTION 'This bank row cannot be matched in its current status.';
    END IF;
    SELECT decision INTO last_decision
    FROM bank_coding_decisions
    WHERE bank_transaction_id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id
    ORDER BY created_at DESC, id DESC LIMIT 1;
    IF last_decision IS NOT NULL AND last_decision <> 'cleared' THEN
        RAISE EXCEPTION 'This bank row has been classified. Clear the classification before matching it.';
    END IF;
    SELECT is_current INTO rec_current
    FROM standardised_records WHERE id = NEW.record_id AND tenant_id = NEW.tenant_id;
    IF rec_current IS NULL OR NOT rec_current THEN
        RAISE EXCEPTION 'Only the current approved record can be matched.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE INDEX IF NOT EXISTS idx_bank_coding_suggestions_row ON bank_coding_suggestions (tenant_id, bank_transaction_id, status);
CREATE INDEX IF NOT EXISTS idx_bank_coding_decisions_row ON bank_coding_decisions (tenant_id, bank_transaction_id, created_at);

-- ============================================================================
-- Integrity rules for exceptions and validation results (migration 009). The same SQL is in database/migrations/009.
-- Safe to run twice.
-- ============================================================================

-- 009_integrity_exceptions_validation.sql
-- Accounting record integrity (Jira: Enforce Accounting Record Integrity and Data Consistency).
--   1. An exception must belong to the same company as its document.
--   2. An exception's resolved time always agrees with its status (filled or cleared by the database).
--   3. A validation result's flags must agree with its status (passed never blocks approval, failed always does).
--   4. Validation results and exceptions record the extraction run they came from.
--   5. Two read only views list field values that disagree with their state, and open exceptions from an older run.
-- Not done on purpose: no uniqueness rule on validation_results or exceptions, no "one extraction per job" rule,
-- and no hard rule on extracted field values.

-- ---------------------------------------------------------------- 1. exceptions belong to their document's company
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_exceptions_document_tenant') THEN
        ALTER TABLE exceptions ADD CONSTRAINT fk_exceptions_document_tenant
            FOREIGN KEY (document_id, tenant_id) REFERENCES documents (id, tenant_id) ON DELETE CASCADE;
    END IF;
END $$;

-- ---------------------------------------------------------------- 2. resolved time always agrees with the status
CREATE OR REPLACE FUNCTION exceptions_keep_resolved_time() RETURNS trigger AS $$
BEGIN
    IF NEW.status = 'resolved' THEN
        IF NEW.resolved_at IS NULL THEN
            NEW.resolved_at := now();
        END IF;
    ELSE
        NEW.resolved_at := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_exceptions_keep_resolved_time ON exceptions;
CREATE TRIGGER trg_exceptions_keep_resolved_time
    BEFORE INSERT OR UPDATE ON exceptions
    FOR EACH ROW EXECUTE FUNCTION exceptions_keep_resolved_time();

-- Old rows that were reopened without clearing the time: the trigger above would clear it anyway.
UPDATE exceptions SET resolved_at = NULL WHERE status <> 'resolved' AND resolved_at IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_exceptions_resolved_time') THEN
        ALTER TABLE exceptions ADD CONSTRAINT ck_exceptions_resolved_time
            CHECK ((status = 'resolved') = (resolved_at IS NOT NULL));
    END IF;
END $$;

-- ---------------------------------------------------------------- 3. validation result flags agree with the status
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_validation_passed_flags') THEN
        ALTER TABLE validation_results ADD CONSTRAINT ck_validation_passed_flags
            CHECK (status <> 'passed' OR (prevents_approval = FALSE AND requires_review = FALSE));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_validation_failed_blocks') THEN
        ALTER TABLE validation_results ADD CONSTRAINT ck_validation_failed_blocks
            CHECK (status <> 'failed' OR prevents_approval = TRUE);
    END IF;
END $$;

-- ---------------------------------------------------------------- 4. results and exceptions know their extraction run
ALTER TABLE validation_results ADD COLUMN IF NOT EXISTS extraction_id UUID;
ALTER TABLE exceptions ADD COLUMN IF NOT EXISTS extraction_id UUID;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_validation_results_extraction') THEN
        ALTER TABLE validation_results ADD CONSTRAINT fk_validation_results_extraction
            FOREIGN KEY (extraction_id, document_id) REFERENCES raw_extractions (id, document_id) ON DELETE RESTRICT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_exceptions_extraction') THEN
        ALTER TABLE exceptions ADD CONSTRAINT fk_exceptions_extraction
            FOREIGN KEY (extraction_id, document_id) REFERENCES raw_extractions (id, document_id) ON DELETE RESTRICT;
    END IF;
END $$;

-- When the code does not say which run a row belongs to, use the document's current run.
-- Rows that already exist keep an empty extraction_id: their run is unknown, and the database does not guess.
CREATE OR REPLACE FUNCTION fill_current_extraction() RETURNS trigger AS $$
BEGIN
    IF NEW.extraction_id IS NULL THEN
        SELECT id INTO NEW.extraction_id
        FROM raw_extractions WHERE document_id = NEW.document_id AND is_current;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_validation_results_fill_extraction ON validation_results;
CREATE TRIGGER trg_validation_results_fill_extraction
    BEFORE INSERT ON validation_results
    FOR EACH ROW EXECUTE FUNCTION fill_current_extraction();

DROP TRIGGER IF EXISTS trg_exceptions_fill_extraction ON exceptions;
CREATE TRIGGER trg_exceptions_fill_extraction
    BEFORE INSERT ON exceptions
    FOR EACH ROW EXECUTE FUNCTION fill_current_extraction();

CREATE INDEX IF NOT EXISTS idx_validation_results_extraction ON validation_results (extraction_id) WHERE extraction_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_exceptions_extraction ON exceptions (extraction_id) WHERE extraction_id IS NOT NULL;

-- ---------------------------------------------------------------- 5. views for data that needs attention
-- Field values that disagree with their state. They are stored as they are and reported here, not rejected.
CREATE OR REPLACE VIEW field_prediction_inconsistencies AS
SELECT id, document_id, extraction_id, field_key, extraction_state, raw_value, normalized_value, current_value,
       CASE
           WHEN extraction_state = 'missing' AND (raw_value IS NOT NULL OR normalized_value IS NOT NULL) THEN 'missing_but_has_value'
           WHEN extraction_state = 'resolved' AND raw_value IS NULL AND normalized_value IS NULL THEN 'resolved_but_no_value'
           ELSE 'unclear_but_no_candidates'
       END AS problem
FROM field_predictions
WHERE (extraction_state = 'missing' AND (raw_value IS NOT NULL OR normalized_value IS NOT NULL))
   OR (extraction_state = 'resolved' AND raw_value IS NULL AND normalized_value IS NULL)
   OR (extraction_state IN ('ambiguous', 'conflict') AND jsonb_array_length(candidates) = 0);

-- Open exceptions that were made from an older extraction run than the document's current one.
CREATE OR REPLACE VIEW stale_open_exceptions AS
SELECT e.id, e.tenant_id, e.document_id, e.type, e.severity, e.status, e.message, e.created_at,
       e.extraction_id AS exception_extraction_id, cur.id AS current_extraction_id
FROM exceptions e
JOIN raw_extractions cur ON cur.document_id = e.document_id AND cur.is_current
WHERE e.status <> 'resolved' AND e.extraction_id IS NOT NULL AND e.extraction_id <> cur.id;

-- ============================================================================
-- Migration 010 (tables the backend needs: demo registry, backup codes protections) and
-- migration 011 (alignment with the final JSON, user columns, views, bank amount fix).
-- The same SQL is in database/migrations/010 and 011. Safe to run twice.
-- ============================================================================

-- 010_backend_required_tables.sql
-- Tables the backend code already depends on; without them some routes fail with "relation does not exist".
--   1. benchmark_demo_tenants and benchmark_demo_documents (the registry from Jonathan's handoff package).
--      The approver and importer must belong to the same company as the registration.
--   2. mfa_backup_codes, used by POST /api/auth/backup-codes, with extra protections.

-- ---------------------------------------------------------------- 1. demo registry
CREATE TABLE IF NOT EXISTS benchmark_demo_tenants (
    tenant_id   UUID PRIMARY KEY REFERENCES tenants(id) ON DELETE RESTRICT,
    enabled     BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by UUID NOT NULL,
    rationale   TEXT NOT NULL CHECK (length(trim(rationale)) > 0),
    approved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (approved_by, tenant_id) REFERENCES users(id, tenant_id)
);

CREATE TABLE IF NOT EXISTS benchmark_demo_documents (
    tenant_id           UUID NOT NULL REFERENCES benchmark_demo_tenants(tenant_id),
    dataset_id          TEXT NOT NULL,
    benchmark_revision  TEXT NOT NULL,
    demo_code           TEXT NOT NULL CHECK (demo_code ~ '^(INV|BIL|REC)[0-9]{5}$'),
    sample_id           TEXT NOT NULL,
    source_sha256       TEXT NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    gold_manifest_sha256 TEXT NOT NULL CHECK (gold_manifest_sha256 ~ '^[0-9a-f]{64}$'),
    document_id         UUID NOT NULL,
    imported_by         UUID NOT NULL,
    imported_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, dataset_id, benchmark_revision, sample_id),
    UNIQUE (tenant_id, dataset_id, benchmark_revision, demo_code),
    UNIQUE (tenant_id, dataset_id, benchmark_revision, source_sha256),
    UNIQUE (tenant_id, document_id),
    FOREIGN KEY (document_id, tenant_id) REFERENCES documents(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (imported_by, tenant_id) REFERENCES users(id, tenant_id)
);

-- A registration is never edited. A change means a new benchmark revision.
CREATE OR REPLACE FUNCTION benchmark_demo_registration_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Demo source registrations are immutable; use a new benchmark revision';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS benchmark_demo_registration_immutable ON benchmark_demo_documents;
CREATE TRIGGER benchmark_demo_registration_immutable
    BEFORE UPDATE OR DELETE ON benchmark_demo_documents
    FOR EACH ROW EXECUTE FUNCTION benchmark_demo_registration_immutable();

-- ---------------------------------------------------------------- 2. backup codes
CREATE TABLE IF NOT EXISTS mfa_backup_codes (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash  TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    used_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_mfa_backup_codes_user_unused ON mfa_backup_codes (user_id) WHERE used_at IS NULL;

-- Added on top of the schema file's version: the same code twice for one user, and a blank hash, are refused.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_mfa_backup_codes_user_hash') THEN
        ALTER TABLE mfa_backup_codes ADD CONSTRAINT uq_mfa_backup_codes_user_hash UNIQUE (user_id, code_hash);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_mfa_backup_codes_hash') THEN
        ALTER TABLE mfa_backup_codes ADD CONSTRAINT ck_mfa_backup_codes_hash CHECK (btrim(code_hash) <> '');
    END IF;
END $$;

-- Only used_at may change, and it can only go from empty to filled.
CREATE OR REPLACE FUNCTION mfa_backup_code_guard() RETURNS trigger AS $$
BEGIN
    IF NEW.user_id <> OLD.user_id OR NEW.code_hash <> OLD.code_hash OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'A backup code cannot be edited. Generate new codes instead.';
    END IF;
    IF OLD.used_at IS NOT NULL AND NEW.used_at IS DISTINCT FROM OLD.used_at THEN
        RAISE EXCEPTION 'A used backup code cannot be reused.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_mfa_backup_code_guard ON mfa_backup_codes;
CREATE TRIGGER trg_mfa_backup_code_guard
    BEFORE UPDATE ON mfa_backup_codes
    FOR EACH ROW EXECUTE FUNCTION mfa_backup_code_guard();

-- 011_json_alignment_and_user_columns.sql
--   1. Corrections can carry a reason.
--   2. Line items can store extra line cells from the prediction JSON, and the service's row id.
--   3. An extraction records its predicted document type, extractor version, configuration hash and capture time.
--   4. The original extraction is protected: only is_current may change.
--   5. Exceptions record the uploader of the document, and a view shows names.
--   6. A view gives the cash summary per company and currency.
--   7. A bank import can be 'discarded', but not while its rows are in a match.
--   8. A 0.00 in a bank row's unused debit or credit column is stored as empty.
-- No column is renamed or removed, so the running backend keeps working.

-- ---------------------------------------------------------------- 1. a reason for every correction
ALTER TABLE field_corrections ADD COLUMN IF NOT EXISTS reason TEXT CHECK (reason IS NULL OR btrim(reason) <> '');
ALTER TABLE line_item_corrections ADD COLUMN IF NOT EXISTS reason TEXT CHECK (reason IS NULL OR btrim(reason) <> '');

-- ---------------------------------------------------------------- 2. extra line cells and the service row id
ALTER TABLE line_items ADD COLUMN IF NOT EXISTS extra_fields JSONB NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(extra_fields) = 'object');
ALTER TABLE line_items ADD COLUMN IF NOT EXISTS prediction_row_id TEXT;

-- ---------------------------------------------------------------- 3 and 4. extraction metadata and protection
-- The protection is dropped first so this file can run twice: it must not block its own backfill below.
DROP TRIGGER IF EXISTS trg_raw_extractions_protect ON raw_extractions;

ALTER TABLE raw_extractions ADD COLUMN IF NOT EXISTS predicted_document_type TEXT
    CHECK (predicted_document_type IS NULL OR predicted_document_type IN ('invoice', 'bill', 'receipt', 'credit_note', 'debit_note', 'unknown'));
ALTER TABLE raw_extractions ADD COLUMN IF NOT EXISTS extractor_version TEXT;
ALTER TABLE raw_extractions ADD COLUMN IF NOT EXISTS configuration_sha256 TEXT
    CHECK (configuration_sha256 IS NULL OR configuration_sha256 ~ '^[0-9a-f]{64}$');
ALTER TABLE raw_extractions ADD COLUMN IF NOT EXISTS captured_at TIMESTAMPTZ;

-- New extractions: copy the metadata out of raw_json when the keys exist and are valid. Anything else stays empty.
CREATE OR REPLACE FUNCTION raw_extractions_fill_metadata() RETURNS trigger AS $$
DECLARE
    v TEXT;
BEGIN
    IF NEW.predicted_document_type IS NULL THEN
        v := NEW.raw_json->>'predicted_document_type';
        IF v IN ('invoice', 'bill', 'receipt', 'credit_note', 'debit_note', 'unknown') THEN
            NEW.predicted_document_type := v;
        END IF;
    END IF;
    IF NEW.extractor_version IS NULL THEN
        NEW.extractor_version := NEW.raw_json->>'extractor_version';
    END IF;
    IF NEW.configuration_sha256 IS NULL THEN
        v := NEW.raw_json->>'configuration_sha256';
        IF v ~ '^[0-9a-f]{64}$' THEN
            NEW.configuration_sha256 := v;
        END IF;
    END IF;
    IF NEW.captured_at IS NULL THEN
        BEGIN
            NEW.captured_at := (NEW.raw_json->>'captured_at')::timestamptz;
        EXCEPTION WHEN others THEN
            NEW.captured_at := NULL;
        END;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_raw_extractions_fill_metadata ON raw_extractions;
CREATE TRIGGER trg_raw_extractions_fill_metadata
    BEFORE INSERT ON raw_extractions
    FOR EACH ROW EXECUTE FUNCTION raw_extractions_fill_metadata();

-- Existing extractions: the same copy, once. captured_at is left empty for old rows.
UPDATE raw_extractions
SET predicted_document_type = CASE WHEN raw_json->>'predicted_document_type' IN ('invoice', 'bill', 'receipt', 'credit_note', 'debit_note', 'unknown')
                                   THEN raw_json->>'predicted_document_type' END,
    extractor_version = raw_json->>'extractor_version',
    configuration_sha256 = CASE WHEN raw_json->>'configuration_sha256' ~ '^[0-9a-f]{64}$' THEN raw_json->>'configuration_sha256' END
WHERE predicted_document_type IS NULL AND extractor_version IS NULL AND configuration_sha256 IS NULL
  AND (raw_json->>'predicted_document_type' IS NOT NULL OR raw_json->>'extractor_version' IS NOT NULL OR raw_json->>'configuration_sha256' IS NOT NULL);

-- The original prediction stays as it was. The only change the code makes is switching is_current.
CREATE OR REPLACE FUNCTION raw_extractions_protect() RETURNS trigger AS $$
BEGIN
    IF (to_jsonb(NEW) - 'is_current') <> (to_jsonb(OLD) - 'is_current') THEN
        RAISE EXCEPTION 'An original extraction cannot be edited. Only is_current can change.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_raw_extractions_protect
    BEFORE UPDATE ON raw_extractions
    FOR EACH ROW EXECUTE FUNCTION raw_extractions_protect();

-- ---------------------------------------------------------------- 5. the user who uploaded the document behind an exception
ALTER TABLE exceptions ADD COLUMN IF NOT EXISTS uploaded_by UUID REFERENCES users(id) ON DELETE SET NULL;

CREATE OR REPLACE FUNCTION exceptions_fill_uploaded_by() RETURNS trigger AS $$
BEGIN
    IF NEW.uploaded_by IS NULL THEN
        SELECT d.owner_id INTO NEW.uploaded_by
        FROM documents d JOIN users u ON u.id = d.owner_id AND u.tenant_id = d.tenant_id
        WHERE d.id = NEW.document_id AND d.tenant_id = NEW.tenant_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_exceptions_fill_uploaded_by ON exceptions;
CREATE TRIGGER trg_exceptions_fill_uploaded_by
    BEFORE INSERT ON exceptions
    FOR EACH ROW EXECUTE FUNCTION exceptions_fill_uploaded_by();

-- Existing exceptions get the document's owner as the uploader.
UPDATE exceptions e SET uploaded_by = d.owner_id
FROM documents d JOIN users u ON u.id = d.owner_id AND u.tenant_id = d.tenant_id
WHERE e.document_id = d.id AND e.tenant_id = d.tenant_id AND e.uploaded_by IS NULL;

CREATE INDEX IF NOT EXISTS idx_exceptions_uploaded_by ON exceptions (uploaded_by) WHERE uploaded_by IS NOT NULL;

-- Each exception with the names of the people involved.
CREATE OR REPLACE VIEW exceptions_with_user AS
SELECT e.id, e.tenant_id, e.document_id, d.document_code, d.original_filename,
       e.type, e.severity, e.status, e.message, e.created_at, e.resolved_at,
       e.uploaded_by, up.name AS uploaded_by_name, up.email AS uploaded_by_email,
       e.assigned_to, asg.name AS assigned_to_name
FROM exceptions e
JOIN documents d ON d.id = e.document_id
LEFT JOIN users up ON up.id = e.uploaded_by
LEFT JOIN users asg ON asg.id = e.assigned_to;

-- ---------------------------------------------------------------- 6. cash summary per company and currency
-- Money in is the sum of credits, money out is the sum of debits, and "verified" means the row is matched.
CREATE OR REPLACE VIEW bank_cash_summary AS
SELECT tenant_id, currency,
       COALESCE(sum(credit_decimal), 0) AS money_in,
       COALESCE(sum(debit_decimal), 0) AS money_out,
       COALESCE(sum(credit_decimal) FILTER (WHERE status = 'matched'), 0) AS verified_in,
       COALESCE(sum(debit_decimal) FILTER (WHERE status = 'matched'), 0) AS verified_out
FROM bank_transactions
WHERE direction IS NOT NULL AND status <> 'ignored'
GROUP BY tenant_id, currency;

-- ---------------------------------------------------------------- 7. discarding a bank import
DO $$
DECLARE
    c RECORD;
BEGIN
    -- Drop the old status rule whatever it is called: the one that lists the statuses but not 'discarded'.
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'bank_imports'::regclass AND contype = 'c'
               AND position('previewed' in pg_get_constraintdef(oid)) > 0 AND position('discarded' in pg_get_constraintdef(oid)) = 0
    LOOP
        EXECUTE 'ALTER TABLE bank_imports DROP CONSTRAINT ' || quote_ident(c.conname);
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_bank_imports_status') THEN
        ALTER TABLE bank_imports ADD CONSTRAINT ck_bank_imports_status
            CHECK (status IN ('previewed', 'confirmed', 'failed', 'reverted', 'discarded'));
    END IF;
END $$;

CREATE OR REPLACE FUNCTION bank_import_status_guard() RETURNS trigger AS $$
BEGIN
    IF NEW.status IN ('discarded', 'reverted') AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF EXISTS (SELECT 1 FROM bank_transactions b
                   WHERE b.import_id = NEW.id AND b.tenant_id = NEW.tenant_id AND b.status IN ('proposed', 'matched')) THEN
            RAISE EXCEPTION 'Reject or reverse the matches before discarding or reverting this import.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_import_status_guard ON bank_imports;
CREATE TRIGGER trg_bank_import_status_guard
    BEFORE UPDATE OF status ON bank_imports
    FOR EACH ROW EXECUTE FUNCTION bank_import_status_guard();

-- ---------------------------------------------------------------- 8. zero in the unused debit or credit column
-- Bank files usually show 0.00 in the column that does not apply. The backend passes that 0.00 straight through,
-- and the rule on bank rows (a Money Out row has no credit, a Money In row has no debit) would refuse the whole import.
-- A zero amount means "nothing in this column", so it is stored as empty.
CREATE OR REPLACE FUNCTION bank_transactions_normalise_amounts() RETURNS trigger AS $$
BEGIN
    IF NEW.debit_decimal = 0 THEN
        NEW.debit_decimal := NULL;
    END IF;
    IF NEW.credit_decimal = 0 THEN
        NEW.credit_decimal := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_transactions_normalise_amounts ON bank_transactions;
CREATE TRIGGER trg_bank_transactions_normalise_amounts
    BEFORE INSERT ON bank_transactions
    FOR EACH ROW EXECUTE FUNCTION bank_transactions_normalise_amounts();

-- ============================================================================
-- Consolidated migration: 012_internal_ledger_foundation.sql
-- ============================================================================
-- Internal PoC ledger foundation.
-- This migration records accounting data only; it never initiates payments or
-- integrates with an external ERP/general ledger. Apply transactionally.

CREATE TABLE IF NOT EXISTS accounting_periods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    period_code TEXT NOT NULL,
    starts_on DATE NOT NULL,
    ends_on DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, period_code),
    CHECK (starts_on <= ends_on)
);

CREATE TABLE IF NOT EXISTS ledger_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN ('asset','liability','equity','income','expense')),
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, code)
    ,UNIQUE (id, tenant_id)
);

CREATE TABLE IF NOT EXISTS journal_headers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    period_id UUID NOT NULL REFERENCES accounting_periods(id) ON DELETE RESTRICT,
    idempotency_key TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('document','adjustment','settlement','reversal','manual')),
    source_id UUID,
    status TEXT NOT NULL DEFAULT 'posted' CHECK (status IN ('draft','posted','reversed')),
    journal_date DATE NOT NULL,
    description TEXT NOT NULL,
    reversed_journal_id UUID REFERENCES journal_headers(id) ON DELETE RESTRICT,
    posted_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    posted_at TIMESTAMPTZ,
    UNIQUE (tenant_id, idempotency_key),
    UNIQUE (id, tenant_id)
);

CREATE TABLE IF NOT EXISTS journal_lines (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL,
    journal_id UUID NOT NULL,
    account_id UUID NOT NULL,
    line_number INTEGER NOT NULL CHECK (line_number > 0),
    description TEXT NOT NULL DEFAULT '',
    debit NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (debit >= 0),
    credit NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (credit >= 0),
    source_field TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (journal_id, line_number),
    FOREIGN KEY (journal_id, tenant_id) REFERENCES journal_headers(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id) ON DELETE RESTRICT,
    CHECK ((debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0))
);

CREATE INDEX IF NOT EXISTS idx_journal_headers_source ON journal_headers(tenant_id, source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_journal_lines_account ON journal_lines(tenant_id, account_id, journal_id);

CREATE OR REPLACE FUNCTION ledger_journal_guard() RETURNS trigger AS $$
DECLARE
    total_debit NUMERIC(18,2);
    total_credit NUMERIC(18,2);
    h journal_headers%ROWTYPE;
BEGIN
    SELECT * INTO h FROM journal_headers WHERE id = NEW.id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF h.status <> 'draft' THEN
        SELECT COALESCE(SUM(debit),0), COALESCE(SUM(credit),0)
          INTO total_debit, total_credit
          FROM journal_lines WHERE journal_id = NEW.id AND tenant_id = NEW.tenant_id;
        IF total_debit <> total_credit OR total_debit = 0 THEN
            RAISE EXCEPTION 'Posted journal must have non-zero balanced debit and credit totals.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- A posted journal cannot be edited or deleted. Reversals are new journals.
CREATE OR REPLACE FUNCTION ledger_append_only() RETURNS trigger AS $$
DECLARE journal_status TEXT;
BEGIN
    IF TG_OP IN ('UPDATE','DELETE') AND TG_TABLE_NAME = 'journal_lines' THEN
        SELECT status INTO journal_status FROM journal_headers WHERE id = OLD.journal_id AND tenant_id = OLD.tenant_id;
    ELSE
        journal_status := OLD.status;
    END IF;
    IF TG_OP IN ('UPDATE','DELETE') AND journal_status <> 'draft' THEN
        RAISE EXCEPTION 'Posted ledger history is append-only; create a reversal journal.';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_ledger_headers_append_only ON journal_headers;
CREATE TRIGGER trg_ledger_headers_append_only BEFORE UPDATE OR DELETE ON journal_headers
FOR EACH ROW EXECUTE FUNCTION ledger_append_only();

DROP TRIGGER IF EXISTS trg_ledger_lines_append_only ON journal_lines;
CREATE TRIGGER trg_ledger_lines_append_only BEFORE UPDATE OR DELETE ON journal_lines
FOR EACH ROW EXECUTE FUNCTION ledger_append_only();

-- ============================================================================
-- Consolidated migration: 013_settlements_allocations.sql
-- ============================================================================
-- Internal settlement records and many-to-many allocations.
-- A settlement records a payment already made; it never initiates one.

CREATE TABLE IF NOT EXISTS settlements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    settlement_ref TEXT NOT NULL,
    settlement_date DATE NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('money_in','money_out')),
    amount NUMERIC(18,2) NOT NULL CHECK (amount > 0),
    currency CHAR(3) NOT NULL CHECK (currency = upper(currency)),
    source_type TEXT NOT NULL CHECK (source_type IN ('bank_import','manual_record','document_evidence')),
    source_id UUID,
    status TEXT NOT NULL DEFAULT 'recorded' CHECK (status IN ('recorded','voided')),
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, settlement_ref),
    UNIQUE (id, tenant_id)
);

CREATE TABLE IF NOT EXISTS settlement_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    settlement_id UUID NOT NULL,
    record_id UUID NOT NULL,
    amount NUMERIC(18,2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','reversed')),
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reversed_at TIMESTAMPTZ,
    reversal_reason TEXT,
    reverses_allocation_id UUID,
    UNIQUE (id, tenant_id),
    FOREIGN KEY (settlement_id, tenant_id) REFERENCES settlements(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (record_id, tenant_id) REFERENCES standardised_records(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (reverses_allocation_id, tenant_id) REFERENCES settlement_allocations(id, tenant_id) ON DELETE RESTRICT,
    CHECK (status = 'active' OR (reversed_at IS NOT NULL AND btrim(COALESCE(reversal_reason,'')) <> ''))
);

CREATE INDEX IF NOT EXISTS idx_settlements_tenant_date ON settlements(tenant_id, settlement_date);
CREATE UNIQUE INDEX IF NOT EXISTS uq_settlement_bank_source
    ON settlements(tenant_id, source_type, source_id)
    WHERE source_type = 'bank_import' AND source_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_allocations_settlement ON settlement_allocations(tenant_id, settlement_id, status);
CREATE INDEX IF NOT EXISTS idx_allocations_record ON settlement_allocations(tenant_id, record_id, status);

-- Allocation history is append-only. Undo is represented by a new reversed row,
-- not by editing the original allocation.
CREATE OR REPLACE FUNCTION settlement_allocation_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP IN ('UPDATE','DELETE') THEN
        RAISE EXCEPTION 'Settlement allocation history is append-only; create a reversal allocation.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_settlement_allocations_append_only ON settlement_allocations;
CREATE TRIGGER trg_settlement_allocations_append_only
BEFORE UPDATE OR DELETE ON settlement_allocations
FOR EACH ROW EXECUTE FUNCTION settlement_allocation_append_only();

CREATE OR REPLACE FUNCTION settlement_allocation_guard() RETURNS trigger AS $$
DECLARE
    s settlements%ROWTYPE;
    r standardised_records%ROWTYPE;
    used_settlement NUMERIC(18,2);
    used_record NUMERIC(18,2);
BEGIN
    IF NEW.status <> 'active' THEN RETURN NEW; END IF;
    SELECT * INTO s FROM settlements WHERE id = NEW.settlement_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF s.status <> 'recorded' THEN RAISE EXCEPTION 'Only recorded settlements can be allocated.'; END IF;
    SELECT * INTO r FROM standardised_records WHERE id = NEW.record_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF NOT FOUND OR NOT r.is_current OR r.total_amount IS NULL THEN
        RAISE EXCEPTION 'Only a current approved record with a total can be allocated.';
    END IF;
    IF r.currency <> s.currency THEN RAISE EXCEPTION 'Settlement and record currencies must match.'; END IF;
    -- An active row that has a reversal row was undone and no longer uses capacity.
    SELECT COALESCE(SUM(a.amount),0) INTO used_settlement FROM settlement_allocations a
      WHERE a.settlement_id=NEW.settlement_id AND a.tenant_id=NEW.tenant_id AND a.status='active'
        AND NOT EXISTS (SELECT 1 FROM settlement_allocations reversal
          WHERE reversal.tenant_id=a.tenant_id AND reversal.reverses_allocation_id=a.id);
    SELECT COALESCE(SUM(a.amount),0) INTO used_record FROM settlement_allocations a
      WHERE a.record_id=NEW.record_id AND a.tenant_id=NEW.tenant_id AND a.status='active'
        AND NOT EXISTS (SELECT 1 FROM settlement_allocations reversal
          WHERE reversal.tenant_id=a.tenant_id AND reversal.reverses_allocation_id=a.id);
    IF used_settlement + NEW.amount > s.amount THEN RAISE EXCEPTION 'Settlement allocation exceeds the unmatched amount.'; END IF;
    IF used_record + NEW.amount > r.total_amount THEN RAISE EXCEPTION 'Record allocation exceeds the unmatched amount.'; END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_settlement_allocation_guard ON settlement_allocations;
CREATE TRIGGER trg_settlement_allocation_guard
BEFORE INSERT ON settlement_allocations
FOR EACH ROW EXECUTE FUNCTION settlement_allocation_guard();

-- Trial balance is derived from posted internal journals only.
CREATE OR REPLACE VIEW internal_trial_balance AS
SELECT j.tenant_id,
       l.account_id,
       a.code,
       a.name,
       a.account_type,
       COALESCE(SUM(l.debit), 0)::NUMERIC(18,2) AS total_debit,
       COALESCE(SUM(l.credit), 0)::NUMERIC(18,2) AS total_credit,
       COALESCE(SUM(l.debit - l.credit), 0)::NUMERIC(18,2) AS net_balance
FROM journal_headers j
JOIN journal_lines l ON l.journal_id = j.id AND l.tenant_id = j.tenant_id
JOIN ledger_accounts a ON a.id = l.account_id AND a.tenant_id = l.tenant_id
-- A reversed journal stays in the totals: its reversal (status posted) offsets it, so the pair nets to zero.
WHERE j.status IN ('posted', 'reversed')
GROUP BY j.tenant_id, l.account_id, a.code, a.name, a.account_type;

-- ============================================================================
-- Consolidated migration: 014_ledger_navigation.sql
-- ============================================================================
-- Expose the internal ledger to workspace roles that can review and post.
INSERT INTO workspace_modules(module_key, role, section, label, route, icon_key, sort_order, enabled)
VALUES
    ('internal-ledger-local-admin', 'local_admin', 'accounting', 'Internal Ledger', '/company/ledger', 'book-open', 75, TRUE),
    ('internal-ledger-accountant', 'accountant', 'accounting', 'Internal Ledger', '/workspace/ledger', 'book-open', 75, TRUE)
ON CONFLICT (module_key) DO UPDATE SET
    section=EXCLUDED.section, label=EXCLUDED.label, route=EXCLUDED.route,
    icon_key=EXCLUDED.icon_key, sort_order=EXCLUDED.sort_order, enabled=TRUE;

-- ============================================================================
-- Consolidated migration: 015_label_internal_poc_ledger.sql
-- ============================================================================
UPDATE workspace_modules
SET label='Internal PoC ledger'
WHERE module_key IN ('internal-ledger-local-admin','internal-ledger-accountant');

-- ============================================================================
-- Consolidated migration: 016_ledger_review_fixes.sql
-- ============================================================================

-- 016_ledger_review_fixes.sql
-- Three fixes found in the ledger review:
--   1. The balanced-journal rule (ledger_journal_guard) existed but had no trigger, so nothing enforced it.
--   2. The append-only trigger blocked every reversal. A posted journal may now become 'reversed' once its reversal exists.
--   3. The session timeout setting now allows the backend default of 480 minutes.

-- ---------------------------------------------------------------- 1. a posted journal must balance, checked when the transaction commits
DROP TRIGGER IF EXISTS trg_ledger_journal_guard ON journal_headers;
CREATE CONSTRAINT TRIGGER trg_ledger_journal_guard
    AFTER INSERT OR UPDATE ON journal_headers
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION ledger_journal_guard();

-- ---------------------------------------------------------------- 2. posted history stays append only, except marking a reversed journal
CREATE OR REPLACE FUNCTION ledger_append_only() RETURNS trigger AS $$
DECLARE
    journal_status TEXT;
BEGIN
    IF TG_TABLE_NAME = 'journal_headers' THEN
        journal_status := OLD.status;
        IF TG_OP = 'UPDATE' THEN
            IF OLD.status = 'posted' AND NEW.status = 'reversed'
               AND (to_jsonb(NEW) - 'status') = (to_jsonb(OLD) - 'status')
               AND EXISTS (SELECT 1 FROM journal_headers r
                           WHERE r.reversed_journal_id = OLD.id AND r.tenant_id = OLD.tenant_id AND r.status = 'posted') THEN
                RETURN NEW;
            END IF;
        END IF;
    ELSE
        SELECT status INTO journal_status FROM journal_headers WHERE id = OLD.journal_id AND tenant_id = OLD.tenant_id;
    END IF;
    IF journal_status IS DISTINCT FROM 'draft' THEN
        RAISE EXCEPTION 'Posted ledger history is append-only; create a reversal journal.';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------- 3. session timeout of 480 minutes
DO $$
DECLARE
    c RECORD;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'workspace_settings'::regclass AND contype = 'c'
               AND position('session_timeout_minutes' in pg_get_constraintdef(oid)) > 0
               AND position('480' in pg_get_constraintdef(oid)) = 0
    LOOP
        EXECUTE 'ALTER TABLE workspace_settings DROP CONSTRAINT ' || quote_ident(c.conname);
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_workspace_settings_session_timeout') THEN
        ALTER TABLE workspace_settings ADD CONSTRAINT ck_workspace_settings_session_timeout
            CHECK (session_timeout_minutes IN (15, 30, 60, 480));
    END IF;
END $$;

ALTER TABLE workspace_settings ALTER COLUMN session_timeout_minutes SET DEFAULT 480;

-- ============================================================================
-- Consolidated migration: 017_amount_due_and_validation_settings.sql
-- ============================================================================

-- 017_amount_due_and_validation_settings.sql
-- Four changes for the validation rules:
--   1. standardised_records.amount_due: the amount still payable (optional; the total is used when empty).
--   2. Validation results can be 'not_applicable', separate from 'not_checked'.
--   3. validation_results.details: JSON with the reason and original result of a check.
--   4. Company settings require_vendor_match and require_customer_match (default off).
-- Negative amounts are allowed in amount_due, because credits stay signed.

-- ---------------------------------------------------------------- 1. amount due on approved records
ALTER TABLE standardised_records ADD COLUMN IF NOT EXISTS amount_due NUMERIC(14,2);

-- Bank matching: a bank row matches the amount due when there is one, otherwise the total. Everything else is unchanged.
CREATE OR REPLACE FUNCTION recon_decision_check() RETURNS trigger AS $$
DECLARE
    c_row   reconciliation_candidates%ROWTYPE;
    tx_row  bank_transactions%ROWTYPE;
    rec_row standardised_records%ROWTYPE;
BEGIN
    SELECT * INTO c_row FROM reconciliation_candidates
    WHERE id = NEW.candidate_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'The match candidate does not exist in this company.';
    END IF;
    SELECT * INTO tx_row FROM bank_transactions WHERE id = c_row.bank_transaction_id FOR UPDATE;
    SELECT * INTO rec_row FROM standardised_records WHERE id = c_row.record_id;

    IF NEW.decision = 'reversed' THEN
        IF c_row.status <> 'confirmed' THEN
            RAISE EXCEPTION 'Only a confirmed match can be reversed.';
        END IF;
        RETURN NEW;
    END IF;

    IF c_row.status <> 'proposed' THEN
        RAISE EXCEPTION 'This match candidate has already been decided.';
    END IF;

    IF NEW.decision = 'confirmed' THEN
        IF tx_row.status NOT IN ('imported', 'proposed') THEN
            RAISE EXCEPTION 'This bank row cannot be matched in its current status.';
        END IF;
        IF tx_row.direction IS NULL OR tx_row.currency IS NULL OR tx_row.signed_amount_decimal IS NULL THEN
            RAISE EXCEPTION 'A bank row with a missing direction, currency or amount needs review first.';
        END IF;
        IF rec_row.currency IS NULL OR rec_row.currency <> tx_row.currency THEN
            RAISE EXCEPTION 'The bank row and the record must have the same currency.';
        END IF;
        IF COALESCE(rec_row.amount_due, rec_row.total_amount) IS NULL OR abs(tx_row.signed_amount_decimal) <> COALESCE(rec_row.amount_due, rec_row.total_amount) THEN
            RAISE EXCEPTION 'Only full amount matches can be confirmed.';
        END IF;
        IF NOT rec_row.is_current OR rec_row.revision_number <> NEW.expected_revision THEN
            RAISE EXCEPTION 'The record changed since it was reviewed.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Settlement allocation: the same rule. Everything else is unchanged.
CREATE OR REPLACE FUNCTION settlement_allocation_guard() RETURNS trigger AS $$
DECLARE
    s settlements%ROWTYPE;
    r standardised_records%ROWTYPE;
    used_settlement NUMERIC(18,2);
    used_record NUMERIC(18,2);
BEGIN
    IF NEW.status <> 'active' THEN RETURN NEW; END IF;
    SELECT * INTO s FROM settlements WHERE id = NEW.settlement_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF s.status <> 'recorded' THEN RAISE EXCEPTION 'Only recorded settlements can be allocated.'; END IF;
    SELECT * INTO r FROM standardised_records WHERE id = NEW.record_id AND tenant_id = NEW.tenant_id FOR UPDATE;
    IF NOT FOUND OR NOT r.is_current OR COALESCE(r.amount_due, r.total_amount) IS NULL THEN
        RAISE EXCEPTION 'Only a current approved record with a total can be allocated.';
    END IF;
    IF r.currency <> s.currency THEN RAISE EXCEPTION 'Settlement and record currencies must match.'; END IF;
    -- An active row that has a reversal row was undone and no longer uses capacity.
    SELECT COALESCE(SUM(a.amount),0) INTO used_settlement FROM settlement_allocations a
      WHERE a.settlement_id=NEW.settlement_id AND a.tenant_id=NEW.tenant_id AND a.status='active'
        AND NOT EXISTS (SELECT 1 FROM settlement_allocations reversal
          WHERE reversal.tenant_id=a.tenant_id AND reversal.reverses_allocation_id=a.id);
    SELECT COALESCE(SUM(a.amount),0) INTO used_record FROM settlement_allocations a
      WHERE a.record_id=NEW.record_id AND a.tenant_id=NEW.tenant_id AND a.status='active'
        AND NOT EXISTS (SELECT 1 FROM settlement_allocations reversal
          WHERE reversal.tenant_id=a.tenant_id AND reversal.reverses_allocation_id=a.id);
    IF used_settlement + NEW.amount > s.amount THEN RAISE EXCEPTION 'Settlement allocation exceeds the unmatched amount.'; END IF;
    IF used_record + NEW.amount > COALESCE(r.amount_due, r.total_amount) THEN RAISE EXCEPTION 'Record allocation exceeds the unmatched amount.'; END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------- 2. the validation result 'not_applicable'
DO $$
DECLARE
    c RECORD;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'validation_results'::regclass AND contype = 'c'
               AND position('not_checked' in pg_get_constraintdef(oid)) > 0
               AND position('not_applicable' in pg_get_constraintdef(oid)) = 0
    LOOP
        EXECUTE 'ALTER TABLE validation_results DROP CONSTRAINT ' || quote_ident(c.conname);
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_validation_results_status') THEN
        ALTER TABLE validation_results ADD CONSTRAINT ck_validation_results_status
            CHECK (status IN ('passed', 'failed', 'not_checked', 'warning', 'not_applicable'));
    END IF;
    -- A rule that does not apply never blocks approval and never needs review.
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_validation_not_applicable_flags') THEN
        ALTER TABLE validation_results ADD CONSTRAINT ck_validation_not_applicable_flags
            CHECK (status <> 'not_applicable' OR (prevents_approval = FALSE AND requires_review = FALSE));
    END IF;
END $$;

-- ---------------------------------------------------------------- 3. details of a check
ALTER TABLE validation_results ADD COLUMN IF NOT EXISTS details JSONB NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(details) = 'object');

-- ---------------------------------------------------------------- 4. per company matching settings
ALTER TABLE validation_rules ADD COLUMN IF NOT EXISTS require_vendor_match BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE validation_rules ADD COLUMN IF NOT EXISTS require_customer_match BOOLEAN NOT NULL DEFAULT FALSE;


-- ----------------------------------------------------------------
-- Bank reconciliation periods 
-- ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bank_reconciliation_periods (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    bank_account_ref TEXT NOT NULL,
    starts_on DATE NOT NULL,
    ends_on DATE NOT NULL,
    opening_balance NUMERIC(18,2) NOT NULL,
    closing_balance NUMERIC(18,2) NOT NULL,
    book_balance NUMERIC(18,2) NOT NULL,
    statement_adjustment NUMERIC(18,2) NOT NULL DEFAULT 0,
    book_adjustment NUMERIC(18,2) NOT NULL DEFAULT 0,
    adjustment_evidence TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','completed')),
    signed_off_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    signed_off_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (starts_on <= ends_on),
    UNIQUE (tenant_id, bank_account_ref, starts_on, ends_on)
);
CREATE TABLE IF NOT EXISTS bank_reconciliation_reopens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    period_id UUID NOT NULL REFERENCES bank_reconciliation_periods(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    reopened_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reopened_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Moved from database/migrations/008_bank_statement_formats.sql
-- Allow bank statement imports from CSV, Excel workbooks, and PDFs.
DO $$
DECLARE
    constraint_name TEXT;
BEGIN
    SELECT conname INTO constraint_name
    FROM pg_constraint
    WHERE conrelid = 'bank_imports'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%input_format%';

    IF constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE bank_imports DROP CONSTRAINT %I', constraint_name);
    END IF;
END $$;

ALTER TABLE bank_imports
    ADD CONSTRAINT bank_imports_input_format_check
    CHECK (input_format IN ('csv', 'xlsx', 'pdf'));

-- ============================================================================
-- Consolidated migration: 018_bank_formats_and_reconciliation_rules.sql
-- ============================================================================

-- 018_bank_formats_and_reconciliation_rules.sql
-- 1. bank_imports.input_format now accepts csv, xlsx and pdf.
-- 2. Rules for the reconciliation period, reopen and anomaly tables, which the backend creates itself.
-- The new rules use NOT VALID: they apply to new and changed rows and do not re-check old ones.

-- ---------------------------------------------------------------- 1. bank statement formats
DO $$
DECLARE
    c RECORD;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'bank_imports'::regclass AND contype = 'c'
               AND position('input_format' in pg_get_constraintdef(oid)) > 0
               AND position('xlsx' in pg_get_constraintdef(oid)) = 0
    LOOP
        EXECUTE 'ALTER TABLE bank_imports DROP CONSTRAINT ' || quote_ident(c.conname);
    END LOOP;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = 'bank_imports'::regclass AND contype = 'c'
                     AND position('input_format' in pg_get_constraintdef(oid)) > 0
                     AND position('xlsx' in pg_get_constraintdef(oid)) > 0) THEN
        ALTER TABLE bank_imports ADD CONSTRAINT bank_imports_input_format_check CHECK (input_format IN ('csv', 'xlsx', 'pdf'));
    END IF;
END $$;

-- ---------------------------------------------------------------- 2. reconciliation periods and their reopen history
-- A period's id together with its company, so other rows can prove they belong to the same company.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_bank_recon_periods_id_tenant') THEN
        ALTER TABLE bank_reconciliation_periods ADD CONSTRAINT uq_bank_recon_periods_id_tenant UNIQUE (id, tenant_id);
    END IF;
    -- the person who signs a period off must belong to the same company
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_bank_recon_period_signoff_tenant') THEN
        ALTER TABLE bank_reconciliation_periods ADD CONSTRAINT fk_bank_recon_period_signoff_tenant
            FOREIGN KEY (signed_off_by, tenant_id) REFERENCES users (id, tenant_id) NOT VALID;
    END IF;
    -- completed means signed off (who and when), and open means not signed off
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_bank_recon_period_signoff') THEN
        ALTER TABLE bank_reconciliation_periods ADD CONSTRAINT ck_bank_recon_period_signoff
            CHECK ((status = 'completed') = (signed_off_by IS NOT NULL AND signed_off_at IS NOT NULL)) NOT VALID;
    END IF;
    -- a reopen belongs to a period of the same company, and is made by a user of that company
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_bank_recon_reopen_period_tenant') THEN
        ALTER TABLE bank_reconciliation_reopens ADD CONSTRAINT fk_bank_recon_reopen_period_tenant
            FOREIGN KEY (period_id, tenant_id) REFERENCES bank_reconciliation_periods (id, tenant_id) NOT VALID;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_bank_recon_reopen_user_tenant') THEN
        ALTER TABLE bank_reconciliation_reopens ADD CONSTRAINT fk_bank_recon_reopen_user_tenant
            FOREIGN KEY (reopened_by, tenant_id) REFERENCES users (id, tenant_id) NOT VALID;
    END IF;
    -- a reopen always has a reason
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_bank_recon_reopen_reason') THEN
        ALTER TABLE bank_reconciliation_reopens ADD CONSTRAINT ck_bank_recon_reopen_reason CHECK (btrim(reason) <> '') NOT VALID;
    END IF;
END $$;

-- A completed period cannot be edited, and it can only leave the completed state when a reopen with a reason was recorded
-- in the same transaction. The backend already does it in that order: it saves the reopen, then sets the period open.
CREATE OR REPLACE FUNCTION bank_recon_period_guard() RETURNS trigger AS $$
BEGIN
    IF OLD.status = 'completed' THEN
        IF NEW.status = 'completed' THEN
            IF (to_jsonb(NEW) - 'updated_at') <> (to_jsonb(OLD) - 'updated_at') THEN
                RAISE EXCEPTION 'A completed reconciliation period cannot be edited. Reopen it first.';
            END IF;
        ELSIF NOT EXISTS (SELECT 1 FROM bank_reconciliation_reopens r
                          WHERE r.period_id = OLD.id AND r.tenant_id = OLD.tenant_id AND r.reopened_at = now()) THEN
            RAISE EXCEPTION 'A completed reconciliation period can only be reopened with a recorded reason.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_recon_period_guard ON bank_reconciliation_periods;
CREATE TRIGGER trg_bank_recon_period_guard
    BEFORE UPDATE ON bank_reconciliation_periods
    FOR EACH ROW EXECUTE FUNCTION bank_recon_period_guard();

-- The reopen history is never edited or deleted.
DROP TRIGGER IF EXISTS trg_bank_recon_reopens_append_only ON bank_reconciliation_reopens;
CREATE TRIGGER trg_bank_recon_reopens_append_only
    BEFORE UPDATE OR DELETE ON bank_reconciliation_reopens
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

-- ============================================================================
-- Consolidated migration: 019_lock_completed_reconciliation_periods.sql
-- ============================================================================

-- 019_lock_completed_reconciliation_periods.sql
-- A completed reconciliation period is now locked.
--   * Bank rows inside a completed period cannot be added, changed or deleted, and their import cannot be discarded or reverted.
--   * The period must be reopened first (a reason is required, from 018).
--   * Every sign-off is saved in bank_reconciliation_signoffs, which is never edited.
-- A bank row belongs to a period when the bank account reference matches and the row's date is between the period's start and end.
-- No backend change is needed.

-- ---------------------------------------------------------------- 1. is this bank row inside a completed period?
CREATE OR REPLACE FUNCTION bank_period_completed(p_tenant UUID, p_import UUID, p_date DATE) RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM bank_reconciliation_periods p
        JOIN bank_imports i ON i.id = p_import AND i.tenant_id = p_tenant
        WHERE p.tenant_id = p_tenant
          AND p.status = 'completed'
          AND p.bank_account_ref = i.source_bank_account_ref
          AND p_date BETWEEN p.starts_on AND p.ends_on
    );
$$ LANGUAGE sql STABLE;

-- ---------------------------------------------------------------- 2. bank rows in a completed period are locked
CREATE OR REPLACE FUNCTION bank_transaction_period_lock() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF bank_period_completed(NEW.tenant_id, NEW.import_id, NEW.posted_date) THEN
            RAISE EXCEPTION 'This bank account period is completed. Reopen it before adding bank rows to it.';
        END IF;
        RETURN NEW;
    END IF;
    IF bank_period_completed(OLD.tenant_id, OLD.import_id, OLD.posted_date) THEN
        RAISE EXCEPTION 'This bank row belongs to a completed reconciliation period. Reopen the period before changing it.';
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_transaction_period_lock ON bank_transactions;
CREATE TRIGGER trg_bank_transaction_period_lock
    BEFORE INSERT OR UPDATE OR DELETE ON bank_transactions
    FOR EACH ROW EXECUTE FUNCTION bank_transaction_period_lock();

-- ---------------------------------------------------------------- 3. their classification is locked too
CREATE OR REPLACE FUNCTION bank_coding_period_lock() RETURNS trigger AS $$
DECLARE
    tx RECORD;
BEGIN
    SELECT import_id, posted_date INTO tx FROM bank_transactions WHERE id = NEW.bank_transaction_id AND tenant_id = NEW.tenant_id;
    IF FOUND AND bank_period_completed(NEW.tenant_id, tx.import_id, tx.posted_date) THEN
        RAISE EXCEPTION 'This bank row belongs to a completed reconciliation period. Reopen the period before classifying it.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_coding_period_lock ON bank_coding_decisions;
CREATE TRIGGER trg_bank_coding_period_lock
    BEFORE INSERT ON bank_coding_decisions
    FOR EACH ROW EXECUTE FUNCTION bank_coding_period_lock();

-- ---------------------------------------------------------------- 4. an import with rows in a completed period cannot be undone
CREATE OR REPLACE FUNCTION bank_import_period_lock() RETURNS trigger AS $$
BEGIN
    IF NEW.status IN ('discarded', 'reverted') AND OLD.status IS DISTINCT FROM NEW.status THEN
        IF EXISTS (SELECT 1 FROM bank_transactions t
                   WHERE t.import_id = NEW.id AND t.tenant_id = NEW.tenant_id
                     AND bank_period_completed(t.tenant_id, t.import_id, t.posted_date)) THEN
            RAISE EXCEPTION 'This import has rows in a completed reconciliation period. Reopen the period before discarding or reverting it.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_import_period_lock ON bank_imports;
CREATE TRIGGER trg_bank_import_period_lock
    BEFORE UPDATE OF status ON bank_imports
    FOR EACH ROW EXECUTE FUNCTION bank_import_period_lock();

-- ---------------------------------------------------------------- 5. a history of every sign-off, with the figures signed off
CREATE TABLE IF NOT EXISTS bank_reconciliation_signoffs (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    period_id     UUID NOT NULL,
    signed_off_by UUID NOT NULL,
    signed_off_at TIMESTAMPTZ NOT NULL,
    snapshot      JSONB NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (period_id, tenant_id) REFERENCES bank_reconciliation_periods (id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (signed_off_by, tenant_id) REFERENCES users (id, tenant_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS idx_bank_recon_signoffs_period ON bank_reconciliation_signoffs (period_id, signed_off_at);

DROP TRIGGER IF EXISTS trg_bank_recon_signoffs_append_only ON bank_reconciliation_signoffs;
CREATE TRIGGER trg_bank_recon_signoffs_append_only
    BEFORE UPDATE OR DELETE ON bank_reconciliation_signoffs
    FOR EACH ROW EXECUTE FUNCTION p1_append_only();

CREATE OR REPLACE FUNCTION bank_recon_signoff_record() RETURNS trigger AS $$
DECLARE
    s RECORD;
    coded INTEGER;
BEGIN
    IF OLD.status IS DISTINCT FROM 'completed' AND NEW.status = 'completed' THEN
        SELECT count(*) AS lines_total,
               count(*) FILTER (WHERE t.status = 'ignored') AS lines_ignored,
               count(*) FILTER (WHERE t.status = 'matched') AS lines_matched,
               COALESCE(sum(t.credit_decimal), 0) AS money_in,
               COALESCE(sum(t.debit_decimal), 0) AS money_out
        INTO s
        FROM bank_transactions t JOIN bank_imports i ON i.id = t.import_id AND i.tenant_id = t.tenant_id
        WHERE t.tenant_id = NEW.tenant_id AND i.status = 'confirmed'
          AND i.source_bank_account_ref = NEW.bank_account_ref AND t.posted_date BETWEEN NEW.starts_on AND NEW.ends_on;
        SELECT count(*) INTO coded
        FROM bank_transactions t JOIN bank_imports i ON i.id = t.import_id AND i.tenant_id = t.tenant_id
        WHERE t.tenant_id = NEW.tenant_id AND i.status = 'confirmed'
          AND i.source_bank_account_ref = NEW.bank_account_ref AND t.posted_date BETWEEN NEW.starts_on AND NEW.ends_on
          AND EXISTS (SELECT 1 FROM bank_coding_decisions cd WHERE cd.bank_transaction_id = t.id AND cd.decision <> 'cleared');
        INSERT INTO bank_reconciliation_signoffs (tenant_id, period_id, signed_off_by, signed_off_at, snapshot)
        VALUES (NEW.tenant_id, NEW.id, NEW.signed_off_by, NEW.signed_off_at,
                jsonb_build_object('bank_account_ref', NEW.bank_account_ref, 'starts_on', NEW.starts_on, 'ends_on', NEW.ends_on,
                                   'lines_total', s.lines_total, 'lines_matched', s.lines_matched, 'lines_ignored', s.lines_ignored, 'lines_coded', coded,
                                   'money_in', s.money_in, 'money_out', s.money_out,
                                   'opening_balance', NEW.opening_balance, 'closing_balance', NEW.closing_balance, 'book_balance', NEW.book_balance,
                                   'statement_adjustment', NEW.statement_adjustment, 'book_adjustment', NEW.book_adjustment,
                                   'adjustment_evidence', NEW.adjustment_evidence));
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_recon_signoff_record ON bank_reconciliation_periods;
CREATE TRIGGER trg_bank_recon_signoff_record
    AFTER UPDATE ON bank_reconciliation_periods
    FOR EACH ROW EXECUTE FUNCTION bank_recon_signoff_record();

-- ============================================================================
-- Consolidated migration: 020_ledger_account_report_fields.sql
-- ============================================================================

-- 020_ledger_account_report_fields.sql
-- Adds statement, normal_balance and report_section to ledger_accounts, so the chart import (coa.csv) can keep them.
-- statement and normal_balance are always filled by a trigger from the account type when not given.
-- report_section may be empty, because it cannot be worked out from the type.
-- (cost of sales and operating expenses are both expenses, so the type cannot tell them apart).

ALTER TABLE ledger_accounts ADD COLUMN IF NOT EXISTS statement TEXT;
ALTER TABLE ledger_accounts ADD COLUMN IF NOT EXISTS normal_balance TEXT;
ALTER TABLE ledger_accounts ADD COLUMN IF NOT EXISTS report_section TEXT;

CREATE OR REPLACE FUNCTION ledger_account_report_defaults() RETURNS trigger AS $$
DECLARE
    st TEXT := CASE WHEN NEW.account_type IN ('asset', 'liability', 'equity') THEN 'balance_sheet' ELSE 'profit_and_loss' END;
    nb TEXT := CASE WHEN NEW.account_type IN ('asset', 'expense') THEN 'debit' ELSE 'credit' END;
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.account_type <> OLD.account_type THEN
        IF NEW.statement IS NOT DISTINCT FROM OLD.statement THEN NEW.statement := st; END IF;
        IF NEW.normal_balance IS NOT DISTINCT FROM OLD.normal_balance THEN NEW.normal_balance := nb; END IF;
    END IF;
    NEW.statement := COALESCE(NEW.statement, st);
    NEW.normal_balance := COALESCE(NEW.normal_balance, nb);
    NEW.report_section := NULLIF(btrim(NEW.report_section), '');
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_ledger_account_report_defaults ON ledger_accounts;
CREATE TRIGGER trg_ledger_account_report_defaults
    BEFORE INSERT OR UPDATE ON ledger_accounts
    FOR EACH ROW EXECUTE FUNCTION ledger_account_report_defaults();

-- fill the accounts that already exist (the trigger works out the values)
UPDATE ledger_accounts SET statement = NULL, normal_balance = NULL WHERE statement IS NULL OR normal_balance IS NULL;

ALTER TABLE ledger_accounts ALTER COLUMN statement SET NOT NULL;
ALTER TABLE ledger_accounts ALTER COLUMN normal_balance SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_ledger_accounts_statement') THEN
        ALTER TABLE ledger_accounts ADD CONSTRAINT ck_ledger_accounts_statement
            CHECK ((account_type IN ('asset', 'liability', 'equity') AND statement = 'balance_sheet')
                OR (account_type IN ('income', 'expense') AND statement = 'profit_and_loss'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_ledger_accounts_normal_balance') THEN
        ALTER TABLE ledger_accounts ADD CONSTRAINT ck_ledger_accounts_normal_balance CHECK (normal_balance IN ('debit', 'credit'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_ledger_accounts_report_section') THEN
        ALTER TABLE ledger_accounts ADD CONSTRAINT ck_ledger_accounts_report_section
            CHECK (report_section IS NULL OR btrim(report_section) <> '');
    END IF;
END $$;

-- ============================================================================
-- Consolidated migration: 20261122_erp_module.sql
-- ============================================================================
-- Plan L1: the internal sales/purchases module ("ERP" pages from latest_update) as reviewed schema.
-- latest_update created these tables during requests (_ensure_erp_schema); here they are part of the
-- schema and `manage.py migrate`. Every statement is idempotent: the same text is in the consolidated
-- schema file for fresh databases and runs again harmlessly on an upgraded one.
--
-- Contacts are NOT a new table: suppliers stay in `vendors` and customers in `customers` (the rows that
-- supplier memory, matching and imports already use); they gain the contact-detail columns below.
-- Only employees, which had no table, get `erp_employees`.
-- Nothing here initiates a payment or a statutory submission.

-- ---------------------------------------------------------------- contacts (L2)
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS contact_code TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS email TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS phone TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS city TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS state TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS postcode TEXT;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS fields JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

ALTER TABLE customers ADD COLUMN IF NOT EXISTS contact_code TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS email TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS phone TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS city TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS state TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS postcode TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS fields JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT true;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS erp_employees (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    legal_name TEXT NOT NULL CHECK (btrim(legal_name) <> ''),
    contact_code TEXT,
    registration_number TEXT,
    email TEXT,
    phone TEXT,
    address TEXT,
    city TEXT,
    state TEXT,
    postcode TEXT,
    fields JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, legal_name),
    UNIQUE (id, tenant_id)
);

-- ---------------------------------------------------------------- latest_update prototype tables
-- A database that served latest_update's ERP requests already has request-time versions of these tables
-- with other columns. They are kept, renamed legacy_*, so no data is lost and the tables below can be
-- created; their contacts are copied into the shared lists (same name = same contact, skipped).
DO $$
DECLARE
    t TEXT;
    prototype BOOLEAN;
BEGIN
    prototype := to_regclass('public.erp_contacts') IS NOT NULL
        OR (to_regclass('public.erp_document_headers') IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='erp_document_headers' AND column_name='vendor_id'));
    IF prototype THEN
        FOREACH t IN ARRAY ARRAY['erp_contacts','erp_products','erp_catalog_entries','erp_document_headers','erp_document_links',
                                 'erp_document_events','erp_document_shares','erp_number_counters',
                                 'myinvois_consolidated_documents','myinvois_consolidated_submissions'] LOOP
            IF to_regclass('public.' || t) IS NOT NULL AND to_regclass('public.legacy_' || t) IS NULL THEN
                EXECUTE format('ALTER TABLE %I RENAME TO %I', t, 'legacy_' || t);
            END IF;
        END LOOP;
        FOREACH t IN ARRAY ARRAY['idx_erp_documents_list','idx_erp_contacts_list','idx_erp_products_list'] LOOP
            IF to_regclass('public.' || t) IS NOT NULL AND to_regclass('public.legacy_' || t) IS NULL THEN
                EXECUTE format('ALTER INDEX %I RENAME TO %I', t, 'legacy_' || t);
            END IF;
        END LOOP;
    END IF;
    IF to_regclass('public.legacy_erp_contacts') IS NOT NULL THEN
        INSERT INTO vendors(tenant_id,vendor_name,registration_number,address,contact_code,email,phone,city,state,postcode,fields,is_active)
            SELECT tenant_id,legal_name,registration_number,address,code,email,phone,city,state,postcode,fields,is_active
            FROM legacy_erp_contacts WHERE kind='supplier' ON CONFLICT (tenant_id, vendor_name) DO NOTHING;
        INSERT INTO customers(tenant_id,customer_name,registration_number,address,contact_code,email,phone,city,state,postcode,fields,is_active)
            SELECT tenant_id,legal_name,registration_number,address,code,email,phone,city,state,postcode,fields,is_active
            FROM legacy_erp_contacts WHERE kind='customer' ON CONFLICT (tenant_id, customer_name) DO NOTHING;
        INSERT INTO erp_employees(tenant_id,legal_name,registration_number,address,contact_code,email,phone,city,state,postcode,fields,is_active)
            SELECT tenant_id,legal_name,registration_number,address,code,email,phone,city,state,postcode,fields,is_active
            FROM legacy_erp_contacts WHERE kind='employee' ON CONFLICT (tenant_id, legal_name) DO NOTHING;
    END IF;
END $$;

-- ---------------------------------------------------------------- products and catalog (L3)
CREATE TABLE IF NOT EXISTS erp_products (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    sku TEXT,
    kind TEXT NOT NULL DEFAULT 'inventory' CHECK (kind IN ('inventory','non-inventory','service','bundle')),
    unit TEXT NOT NULL DEFAULT 'unit',
    sale_price NUMERIC(18,4) NOT NULL DEFAULT 0 CHECK (sale_price >= 0),
    purchase_price NUMERIC(18,4) NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
    quantity NUMERIC(18,3) NOT NULL DEFAULT 0,
    group_name TEXT,
    income_account_id UUID,
    expense_account_id UUID,
    fields JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (income_account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (expense_account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id) ON DELETE RESTRICT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_erp_products_sku ON erp_products(tenant_id, lower(sku)) WHERE sku IS NOT NULL AND btrim(sku) <> '';
CREATE INDEX IF NOT EXISTS idx_erp_products_list ON erp_products(tenant_id, name);

-- One generic table for the small lists (payment terms, methods, currencies, bank accounts, ...).
-- Tags and custom fields are NOT stored here: the API serves them from document_tags and custom_fields.
CREATE TABLE IF NOT EXISTS erp_catalog_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('product-group','category','coupon','content-page','price-level','payment-term',
        'payment-method','currency','asset-type','location','number-format','form-design','bank-account',
        'fixed-asset','store-setting')),
    code TEXT,
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    description TEXT,
    data JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- bank-account entries name the ledger cash/bank account they post to.
    ledger_account_id UUID,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, kind, name),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (ledger_account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id) ON DELETE RESTRICT,
    CHECK (ledger_account_id IS NULL OR kind = 'bank-account')
);
CREATE INDEX IF NOT EXISTS idx_erp_catalog_list ON erp_catalog_entries(tenant_id, kind, name);

-- Default ledger accounts for posting typed documents (L4). Missing rows fall back to the standard
-- chart codes (1100 receivables, 4000 sales, 2030 SST output, 2000 payables, 5000 purchases,
-- 1140 SST input, 1010 bank) in the posting code.
CREATE TABLE IF NOT EXISTS erp_posting_accounts (
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('receivable','revenue','tax_output','payable','expense','tax_input','bank')),
    account_id UUID NOT NULL,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, purpose),
    FOREIGN KEY (account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------- documents (L4)
CREATE TABLE IF NOT EXISTS erp_number_counters (
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_type TEXT NOT NULL,
    next_value INTEGER NOT NULL DEFAULT 1 CHECK (next_value >= 1),
    PRIMARY KEY (tenant_id, document_type)
);

CREATE TABLE IF NOT EXISTS erp_document_headers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (document_type IN ('quotation','sales-order','delivery-order','invoice',
        'credit-note','payment','refund','purchase-order','goods-received','bill','purchase-credit-note',
        'purchase-payment','purchase-refund','money-in','money-out','bank-transfer','stock-adjustment',
        'stock-transfer','journal-entry','contra','deemed-payment','store-order','minipos-order')),
    document_number TEXT NOT NULL CHECK (btrim(document_number) <> ''),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','pending_approval','ready','void')),
    -- At most one contact, from the existing supplier/customer lists or the employee list.
    vendor_id UUID,
    customer_id UUID,
    employee_id UUID,
    contact_name TEXT,
    document_date DATE NOT NULL DEFAULT CURRENT_DATE,
    due_date DATE,
    currency CHAR(3) NOT NULL DEFAULT 'MYR' CHECK (currency = upper(currency)),
    reference_no TEXT,
    description TEXT,
    subtotal NUMERIC(18,2) NOT NULL DEFAULT 0,
    tax_amount NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (tax_amount >= 0),
    total_amount NUMERIC(18,2) NOT NULL DEFAULT 0 CHECK (total_amount >= 0),
    -- {"lines": [...], "tags": [...], "fields": {...}}; lines are validated by the API before they are stored.
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- Bank/cash account (bank-account catalog entry) for payments, refunds, money in/out and transfers.
    bank_account_id UUID,
    -- Posting: set together when a financial document becomes ready; the reversal when it is voided.
    journal_id UUID,
    reversal_journal_id UUID,
    settlement_id UUID,
    posted_at TIMESTAMPTZ,
    void_reason TEXT,
    voided_at TIMESTAMPTZ,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    updated_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, document_type, document_number),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (customer_id, tenant_id) REFERENCES customers(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (employee_id, tenant_id) REFERENCES erp_employees(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (bank_account_id, tenant_id) REFERENCES erp_catalog_entries(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (journal_id, tenant_id) REFERENCES journal_headers(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (reversal_journal_id, tenant_id) REFERENCES journal_headers(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (settlement_id, tenant_id) REFERENCES settlements(id, tenant_id) ON DELETE RESTRICT,
    CHECK (num_nonnulls(vendor_id, customer_id, employee_id) <= 1),
    CHECK (status = 'void' OR (voided_at IS NULL AND reversal_journal_id IS NULL)),
    CHECK (reversal_journal_id IS NULL OR journal_id IS NOT NULL),
    CHECK (journal_id IS NULL OR status IN ('ready','void'))
);
CREATE INDEX IF NOT EXISTS idx_erp_documents_list ON erp_document_headers(tenant_id, document_type, document_date DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_erp_documents_vendor ON erp_document_headers(tenant_id, vendor_id) WHERE vendor_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_erp_documents_customer ON erp_document_headers(tenant_id, customer_id) WHERE customer_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_erp_documents_journal ON erp_document_headers(tenant_id, journal_id) WHERE journal_id IS NOT NULL;

-- Payment or credit note -> the typed invoice/bill it settles. Scanned (standardised) records keep using
-- settlement_allocations; this table only links typed documents.
CREATE TABLE IF NOT EXISTS erp_document_allocations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_document_id UUID NOT NULL,
    target_document_id UUID NOT NULL,
    amount NUMERIC(18,2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','reversed')),
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reversed_at TIMESTAMPTZ,
    UNIQUE (id, tenant_id),
    FOREIGN KEY (source_document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (target_document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE RESTRICT,
    CHECK (source_document_id <> target_document_id),
    CHECK ((status = 'active') = (reversed_at IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_erp_allocations_target ON erp_document_allocations(tenant_id, target_document_id, status);
CREATE INDEX IF NOT EXISTS idx_erp_allocations_source ON erp_document_allocations(tenant_id, source_document_id, status);

CREATE TABLE IF NOT EXISTS erp_document_links (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    source_document_id UUID NOT NULL,
    target_document_id UUID NOT NULL,
    link_type TEXT NOT NULL CHECK (link_type IN ('duplicate','transfer')),
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, source_document_id, target_document_id, link_type),
    FOREIGN KEY (source_document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (target_document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE
);

-- Document history. Deleting a draft removes its events; the deletion itself goes to audit_logs.
CREATE TABLE IF NOT EXISTS erp_document_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    event_type TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    reason TEXT,
    actor_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_erp_events_document ON erp_document_events(tenant_id, document_id, created_at);

-- ---------------------------------------------------------------- share links and MyInvois record (L7)
-- Off by default (ENABLE_SHARE_LINKS). Only the SHA-256 of the token is stored; links expire and can be revoked.
CREATE TABLE IF NOT EXISTS erp_document_shares (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    token_hash TEXT NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    channel TEXT NOT NULL DEFAULT 'link' CHECK (channel IN ('link','email')),
    recipient TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    last_opened_at TIMESTAMPTZ,
    open_count INTEGER NOT NULL DEFAULT 0 CHECK (open_count >= 0),
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE,
    CHECK (expires_at > created_at)
);
CREATE INDEX IF NOT EXISTS idx_erp_shares_document ON erp_document_shares(tenant_id, document_id);

-- Off by default (ENABLE_MYINVOIS_PREP). A prepared consolidation record only: never sent to LHDN.
CREATE TABLE IF NOT EXISTS myinvois_consolidated_submissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_type TEXT NOT NULL CHECK (document_type IN ('invoice','credit-note','bill','purchase-credit-note','minipos-order')),
    date_from DATE NOT NULL,
    date_to DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'prepared' CHECK (status IN ('prepared','cancelled')),
    idempotency_key TEXT NOT NULL,
    total_amount NUMERIC(18,2) NOT NULL DEFAULT 0,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, idempotency_key),
    UNIQUE (id, tenant_id),
    CHECK (date_from <= date_to)
);

CREATE TABLE IF NOT EXISTS myinvois_consolidated_documents (
    submission_id UUID NOT NULL,
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    PRIMARY KEY (submission_id, document_id),
    UNIQUE (tenant_id, document_id),
    FOREIGN KEY (submission_id, tenant_id) REFERENCES myinvois_consolidated_submissions(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------- ledger: typed documents post as their own source
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'journal_headers_source_type_check'
               AND conrelid = 'journal_headers'::regclass
               AND pg_get_constraintdef(oid) NOT LIKE '%erp_document%') THEN
        ALTER TABLE journal_headers DROP CONSTRAINT journal_headers_source_type_check;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'journal_headers_source_type_check'
                   AND conrelid = 'journal_headers'::regclass) THEN
        ALTER TABLE journal_headers ADD CONSTRAINT journal_headers_source_type_check
            CHECK (source_type IN ('document','adjustment','settlement','reversal','manual','erp_document'));
    END IF;
END $$;

-- A statement line can be the posting evidence for a single typed money document.
ALTER TABLE bank_transactions
    ADD COLUMN IF NOT EXISTS recorded_document_id UUID;

-- Keep the link tenant-scoped.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_bank_recorded_document_tenant'
                   AND conrelid = 'bank_transactions'::regclass) THEN
        ALTER TABLE bank_transactions ADD CONSTRAINT fk_bank_recorded_document_tenant
            FOREIGN KEY (recorded_document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id);
    END IF;
END $$;

-- Preserve the imported evidence. The only new transition is attaching its first posted document.
CREATE OR REPLACE FUNCTION bank_transaction_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('proposed', 'matched') THEN
            RAISE EXCEPTION 'A bank row that is part of a match cannot be deleted.';
        END IF;
        RETURN OLD;
    END IF;
    IF (to_jsonb(NEW) - ARRAY['status', 'recorded_document_id'])
        <> (to_jsonb(OLD) - ARRAY['status', 'recorded_document_id']) THEN
        RAISE EXCEPTION 'A bank row is evidence and cannot be edited. Only its status can change.';
    END IF;
    IF NEW.recorded_document_id IS DISTINCT FROM OLD.recorded_document_id
        AND (OLD.recorded_document_id IS NOT NULL OR OLD.status IN ('matched', 'ignored')) THEN
        RAISE EXCEPTION 'A recorded bank document link cannot be changed.';
    END IF;
    IF NEW.recorded_document_id IS NOT NULL AND NEW.status <> 'matched' THEN
        RAISE EXCEPTION 'A bank transaction with a recorded document must be matched.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- A voided money document releases its bank line without changing the imported evidence.
CREATE OR REPLACE FUNCTION bank_transaction_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('proposed', 'matched') THEN
            RAISE EXCEPTION 'A bank row that is part of a match cannot be deleted.';
        END IF;
        RETURN OLD;
    END IF;
    IF (to_jsonb(NEW) - ARRAY['status', 'recorded_document_id'])
        <> (to_jsonb(OLD) - ARRAY['status', 'recorded_document_id']) THEN
        RAISE EXCEPTION 'A bank row is evidence and cannot be edited. Only its status can change.';
    END IF;
    IF NEW.recorded_document_id IS DISTINCT FROM OLD.recorded_document_id
        AND (OLD.recorded_document_id IS NOT NULL OR OLD.status IN ('matched', 'ignored'))
        AND NOT (NEW.recorded_document_id IS NULL AND NEW.status = 'imported' AND EXISTS (
            SELECT 1 FROM erp_document_headers h
            WHERE h.id = OLD.recorded_document_id AND h.tenant_id = OLD.tenant_id AND h.status = 'void'
        )) THEN
        RAISE EXCEPTION 'A recorded bank document link cannot be changed.';
    END IF;
    IF NEW.recorded_document_id IS NOT NULL AND NEW.status <> 'matched' THEN
        RAISE EXCEPTION 'A bank transaction with a recorded document must be matched.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Reopen lines left linked by voids that predate this migration.
WITH reopened AS (
    UPDATE bank_transactions b SET status = 'imported', recorded_document_id = NULL
    FROM erp_document_headers h
    WHERE h.id = b.recorded_document_id AND h.tenant_id = b.tenant_id AND h.status = 'void'
        AND h.document_type IN ('money-in', 'money-out')
    RETURNING b.id, b.tenant_id, h.id AS document_id
)
INSERT INTO audit_logs(tenant_id, user_name, role, action, resource, details)
SELECT tenant_id, 'System', 'system', 'bank.recorded_document_voided', id::text,
    jsonb_build_object('documentId', document_id)::text FROM reopened;

-- Consolidated migration: 20261127_vendor_default_expense_account.sql
-- Supplier-level default for scanned bill posting.
ALTER TABLE vendors ADD COLUMN IF NOT EXISTS default_expense_account_id UUID;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
        WHERE conrelid = 'vendors'::regclass AND conname = 'fk_vendors_default_expense_account') THEN
        ALTER TABLE vendors ADD CONSTRAINT fk_vendors_default_expense_account
            FOREIGN KEY (default_expense_account_id, tenant_id) REFERENCES ledger_accounts(id, tenant_id)
            ON DELETE RESTRICT;
    END IF;
END $$;

-- Suppliers imported from a company pack before this column existed: use the default account code the
-- contacts import kept in supplier_contacts.notes, when it is an expense account in the company's chart.
-- The CASE keeps the jsonb cast to notes the import wrote (other notes are free text).
WITH pack AS (
    SELECT c.tenant_id, c.vendor_id,
           CASE WHEN c.notes LIKE '{%"source": "contacts-import"%}' THEN c.notes::jsonb->>'default_account_code' END AS code
    FROM supplier_contacts c
)
UPDATE vendors v SET default_expense_account_id = a.id
FROM pack p
JOIN ledger_accounts a ON a.tenant_id = p.tenant_id AND a.account_type = 'expense' AND a.code = p.code
WHERE v.default_expense_account_id IS NULL AND p.vendor_id = v.id AND p.tenant_id = v.tenant_id;

-- Consolidated migration: 20261128_planm_sales_documents.sql
-- Plan M (S1): the sales flow KNT issues, printable copies, company identity and one naming rule.
-- Idempotent; the same text is appended to the consolidated schema file.
--
-- * Debit notes (sales and supplier) join the document types.
-- * Quotations move draft -> sent -> accepted / expired (-> converted to an invoice); they never post.
--   Quotations a previous version marked "ready" are "sent".
-- * Every issued document keeps an unchangeable PDF per revision (erp_document_files, append-only).
-- * The company profile carries the identity printed on documents and used to tell sales from purchases.
-- * Contact codes (the CONTACT part of {YYYY-MM-DD}_{CONTACT}_{TYPE}_{NUMBER}.{ext}) are unique per company.

-- ---------------------------------------------------------------- document types and statuses
ALTER TABLE erp_document_headers DROP CONSTRAINT IF EXISTS erp_document_headers_document_type_check;
ALTER TABLE erp_document_headers ADD CONSTRAINT erp_document_headers_document_type_check CHECK (document_type IN (
    'quotation','sales-order','delivery-order','invoice','credit-note','debit-note','payment','refund','purchase-order',
    'goods-received','bill','purchase-credit-note','purchase-debit-note','purchase-payment','purchase-refund','money-in',
    'money-out','bank-transfer','stock-adjustment','stock-transfer','journal-entry','contra','deemed-payment','store-order',
    'minipos-order'));

ALTER TABLE erp_document_headers DROP CONSTRAINT IF EXISTS erp_document_headers_status_check;
UPDATE erp_document_headers SET status='sent', updated_at=now() WHERE document_type='quotation' AND status='ready';
ALTER TABLE erp_document_headers ADD CONSTRAINT erp_document_headers_status_check CHECK (
    status IN ('draft','pending_approval','ready','void','sent','accepted','expired')
    AND (document_type = 'quotation' OR status NOT IN ('sent','accepted','expired'))
    AND (document_type <> 'quotation' OR status <> 'ready'));

-- ---------------------------------------------------------------- issued copies (B8)
CREATE TABLE IF NOT EXISTS erp_document_files (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    document_id UUID NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    -- What the copy shows: the issued document, or the same document marked void.
    reason TEXT NOT NULL CHECK (reason IN ('issued','void')),
    file_name TEXT NOT NULL CHECK (btrim(file_name) <> ''),
    mime_type TEXT NOT NULL DEFAULT 'application/pdf',
    content BYTEA NOT NULL,
    byte_size INTEGER NOT NULL CHECK (byte_size > 0),
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, document_id, revision),
    -- Issued documents are never deleted (the API deletes drafts only); a local reset that removes a company's
    -- documents takes their copies with them.
    FOREIGN KEY (document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_erp_document_files_document ON erp_document_files(tenant_id, document_id, revision DESC);

CREATE OR REPLACE FUNCTION erp_document_files_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    -- Only the cascade from deleting the document itself may remove a copy (its header is already gone then).
    IF TG_OP = 'DELETE' AND NOT EXISTS (SELECT 1 FROM erp_document_headers h
            WHERE h.id = OLD.document_id AND h.tenant_id = OLD.tenant_id) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'Issued document copies are unchangeable; render a new revision instead.';
END $$;
ALTER TABLE erp_document_files DROP CONSTRAINT IF EXISTS erp_document_files_document_id_tenant_id_fkey;
ALTER TABLE erp_document_files ADD CONSTRAINT erp_document_files_document_id_tenant_id_fkey
    FOREIGN KEY (document_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE;
DROP TRIGGER IF EXISTS trg_erp_document_files_append_only ON erp_document_files;
CREATE TRIGGER trg_erp_document_files_append_only BEFORE UPDATE OR DELETE ON erp_document_files
    FOR EACH ROW EXECUTE FUNCTION erp_document_files_append_only();

-- ---------------------------------------------------------------- company identity (M1 letterhead, M2 direction)
-- {"tin","sstNumber","address","phone","email","bankName","bankAccountName","bankAccountNumber","paymentTerms","documentTerms"}
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS profile JSONB NOT NULL DEFAULT '{}'::jsonb;

-- ---------------------------------------------------------------- contact codes (M4)
-- Older rows may repeat a code: keep it on the oldest row, clear it on the others (the API suggests a new one).
WITH ranked AS (
    SELECT id, row_number() OVER (PARTITION BY tenant_id, upper(btrim(contact_code)) ORDER BY created_at, id) AS n
    FROM vendors WHERE contact_code IS NOT NULL AND btrim(contact_code) <> ''
)
UPDATE vendors v SET contact_code = NULL FROM ranked r WHERE r.id = v.id AND r.n > 1;
WITH ranked AS (
    SELECT id, row_number() OVER (PARTITION BY tenant_id, upper(btrim(contact_code)) ORDER BY created_at, id) AS n
    FROM customers WHERE contact_code IS NOT NULL AND btrim(contact_code) <> ''
)
UPDATE customers c SET contact_code = NULL FROM ranked r WHERE r.id = c.id AND r.n > 1;
CREATE UNIQUE INDEX IF NOT EXISTS uq_vendors_contact_code ON vendors(tenant_id, upper(btrim(contact_code)))
    WHERE contact_code IS NOT NULL AND btrim(contact_code) <> '';
CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_contact_code ON customers(tenant_id, upper(btrim(contact_code)))
    WHERE contact_code IS NOT NULL AND btrim(contact_code) <> '';

-- ---------------------------------------------------------------- B1: own sales documents captured by mistake
-- Captured rows are append-only (extractions, records), so a document the company itself issued is excluded rather
-- than deleted: it leaves the Inbox, review lanes and benchmark, and keeps its history for audit.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS excluded_at TIMESTAMPTZ;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS excluded_reason TEXT;
CREATE INDEX IF NOT EXISTS idx_documents_included ON documents(tenant_id, uploaded_at DESC) WHERE excluded_at IS NULL;

-- A quotation has no approval step (draft -> sent): older ones waiting for approval go back to draft.
UPDATE erp_document_headers SET status='draft', updated_at=now() WHERE document_type='quotation' AND status='pending_approval';

-- Plan P1: proof attached to typed records (payments, refunds, money in/out, bank transfers, manual journals).
-- Idempotent; the same text is appended to the consolidated schema file.
--
-- * A file lives in the private document storage (storage_path: s3:// uri or a local path); a link is an https:// address.
-- * media_type is decided from the file's own bytes at upload. Removing is a soft delete (deleted_at): the row and the
--   stored object stay for audit; every upload and removal also writes an audit_logs row.
CREATE TABLE IF NOT EXISTS record_attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    target_type TEXT NOT NULL CHECK (target_type IN ('erp_document')),
    target_id UUID NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('file','link')),
    storage_path TEXT,
    url TEXT,
    original_name TEXT NOT NULL CHECK (btrim(original_name) <> ''),
    media_type TEXT,
    size_bytes INTEGER,
    uploaded_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    deleted_by UUID REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (target_id, tenant_id) REFERENCES erp_document_headers(id, tenant_id) ON DELETE CASCADE,
    CHECK ((kind = 'file' AND storage_path IS NOT NULL AND url IS NULL
            AND media_type IS NOT NULL AND media_type IN ('application/pdf','image/png','image/jpeg','image/webp')
            AND size_bytes IS NOT NULL AND size_bytes BETWEEN 1 AND 10485760)
        OR (kind = 'link' AND url IS NOT NULL AND url ~ '^https://' AND length(url) <= 2000 AND storage_path IS NULL
            AND media_type IS NULL AND size_bytes IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_record_attachments_target ON record_attachments(tenant_id, target_type, target_id, created_at)
    WHERE deleted_at IS NULL;

-- Consolidated migration: 20261202_p1_product_defaults.sql
-- P1 line defaults: a product remembers a default tax-code label, and the tax-code list becomes an editable catalog.
-- Idempotent; the same text is appended to the consolidated schema file.
-- The default income/expense accounts a product offers already exist (erp_products.income_account_id/expense_account_id).
-- Tax is never calculated: a tax code is a label printed on the line, the tax amount is typed.

ALTER TABLE erp_products ADD COLUMN IF NOT EXISTS default_tax_code TEXT;

DO $$
DECLARE
    old_check TEXT;
BEGIN
    SELECT conname INTO old_check FROM pg_constraint
    WHERE conrelid = 'erp_catalog_entries'::regclass AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%''payment-term''%' AND pg_get_constraintdef(oid) NOT LIKE '%''tax-code''%';
    IF old_check IS NOT NULL THEN
        EXECUTE format('ALTER TABLE erp_catalog_entries DROP CONSTRAINT %I', old_check);
        ALTER TABLE erp_catalog_entries ADD CONSTRAINT erp_catalog_entries_kind_check CHECK (kind IN (
            'product-group','category','coupon','content-page','price-level','payment-term','payment-method','currency',
            'asset-type','location','number-format','form-design','bank-account','fixed-asset','store-setting','tax-code'));
    END IF;
END $$;

-- Consolidated migration: 20261205_p1_attachments_keep.sql
-- P1 review: deleting a draft keeps its attachment rows for audit. Idempotent; the same text is appended to the
-- consolidated schema file.
--
-- 20261201 tied record_attachments to its typed record with ON DELETE CASCADE, so deleting a draft payment erased its
-- attachment rows, including ones already removed (soft-deleted) for audit, and with them the only reference to the
-- stored object. The foreign key is replaced by two triggers:
-- * a new or re-targeted attachment must still name a typed record of the same company (what the key checked);
-- * deleting a typed record soft-deletes its attachments (deleted_at, kept if already set): the rows and the stored
--   objects stay, and they leave every list as before.
DO $$
DECLARE
    old_key TEXT;
BEGIN
    FOR old_key IN
        SELECT conname FROM pg_constraint
        WHERE conrelid = 'record_attachments'::regclass AND contype = 'f'
          AND confrelid = 'erp_document_headers'::regclass
    LOOP
        EXECUTE format('ALTER TABLE record_attachments DROP CONSTRAINT %I', old_key);
    END LOOP;
END $$;

CREATE OR REPLACE FUNCTION record_attachments_target_guard() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM erp_document_headers WHERE id = NEW.target_id AND tenant_id = NEW.tenant_id) THEN
        RAISE EXCEPTION 'An attachment must belong to a record of the same company.' USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_record_attachments_target_guard ON record_attachments;
CREATE TRIGGER trg_record_attachments_target_guard BEFORE INSERT OR UPDATE OF target_id, tenant_id ON record_attachments
    FOR EACH ROW EXECUTE FUNCTION record_attachments_target_guard();

CREATE OR REPLACE FUNCTION record_attachments_keep_on_delete() RETURNS trigger AS $$
BEGIN
    UPDATE record_attachments SET deleted_at = COALESCE(deleted_at, now())
    WHERE tenant_id = OLD.tenant_id AND target_type = 'erp_document' AND target_id = OLD.id AND deleted_at IS NULL;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_erp_document_attachments_keep ON erp_document_headers;
CREATE TRIGGER trg_erp_document_attachments_keep AFTER DELETE ON erp_document_headers
    FOR EACH ROW EXECUTE FUNCTION record_attachments_keep_on_delete();

-- Consolidated migration: 20261206_bank_document_match.sql
-- A bank line matched by hand to the money document that already recorded it (a payment voucher, a payment received)
-- can be unmatched with a reason; a line whose money document was created from the line stays fixed. Idempotent; the
-- same text is appended to the consolidated schema file.
--
-- bank_document_matches says how a link was made: an active row (unmatched_at IS NULL) is a manual match. Rows are kept
-- for audit: only the unmatch fields can be set, once, and rows are never deleted.

CREATE TABLE IF NOT EXISTS bank_document_matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    bank_transaction_id UUID NOT NULL REFERENCES bank_transactions(id) ON DELETE RESTRICT,
    document_id UUID NOT NULL REFERENCES erp_document_headers(id) ON DELETE RESTRICT,
    matched_by UUID REFERENCES users(id) ON DELETE SET NULL,
    matched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    unmatched_by UUID REFERENCES users(id) ON DELETE SET NULL,
    unmatched_at TIMESTAMPTZ,
    unmatch_reason TEXT,
    CHECK (unmatched_at IS NULL OR char_length(btrim(COALESCE(unmatch_reason, ''))) >= 5)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_bank_document_matches_active_line
    ON bank_document_matches (tenant_id, bank_transaction_id) WHERE unmatched_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_bank_document_matches_active_document
    ON bank_document_matches (tenant_id, document_id) WHERE unmatched_at IS NULL;

CREATE OR REPLACE FUNCTION bank_document_match_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'A bank document match is kept for audit and cannot be deleted.';
    END IF;
    IF OLD.unmatched_at IS NOT NULL
        OR (to_jsonb(NEW) - ARRAY['unmatched_by', 'unmatched_at', 'unmatch_reason'])
            <> (to_jsonb(OLD) - ARRAY['unmatched_by', 'unmatched_at', 'unmatch_reason']) THEN
        RAISE EXCEPTION 'A bank document match can only be undone once, with a reason.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_bank_document_match_guard ON bank_document_matches;
CREATE TRIGGER trg_bank_document_match_guard
    BEFORE UPDATE OR DELETE ON bank_document_matches
    FOR EACH ROW EXECUTE FUNCTION bank_document_match_guard();

-- The 26 Nov guard, plus one exception: a link made by hand (an active match row) may be cleared, returning the line
-- to imported. Evidence columns stay immutable and a link created from the line still cannot change.
CREATE OR REPLACE FUNCTION bank_transaction_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF OLD.status IN ('proposed', 'matched') THEN
            RAISE EXCEPTION 'A bank row that is part of a match cannot be deleted.';
        END IF;
        RETURN OLD;
    END IF;
    IF (to_jsonb(NEW) - ARRAY['status', 'recorded_document_id'])
        <> (to_jsonb(OLD) - ARRAY['status', 'recorded_document_id']) THEN
        RAISE EXCEPTION 'A bank row is evidence and cannot be edited. Only its status can change.';
    END IF;
    IF NEW.recorded_document_id IS DISTINCT FROM OLD.recorded_document_id
        AND (OLD.recorded_document_id IS NOT NULL OR OLD.status IN ('matched', 'ignored'))
        AND NOT (NEW.recorded_document_id IS NULL AND NEW.status = 'imported' AND (
            EXISTS (
                SELECT 1 FROM erp_document_headers h
                WHERE h.id = OLD.recorded_document_id AND h.tenant_id = OLD.tenant_id AND h.status = 'void'
            )
            OR EXISTS (
                SELECT 1 FROM bank_document_matches m
                WHERE m.tenant_id = OLD.tenant_id AND m.bank_transaction_id = OLD.id
                    AND m.document_id = OLD.recorded_document_id AND m.unmatched_at IS NULL
            )
        )) THEN
        RAISE EXCEPTION 'A recorded bank document link cannot be changed.';
    END IF;
    IF NEW.recorded_document_id IS NOT NULL AND NEW.status <> 'matched' THEN
        RAISE EXCEPTION 'A bank transaction with a recorded document must be matched.';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- One money document is the bank copy of at most one line. Skipped (and left to a person) if old data breaks it.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM bank_transactions WHERE recorded_document_id IS NOT NULL
        GROUP BY tenant_id, recorded_document_id HAVING count(*) > 1
    ) THEN
        CREATE UNIQUE INDEX IF NOT EXISTS uq_bank_transactions_recorded_document
            ON bank_transactions (tenant_id, recorded_document_id) WHERE recorded_document_id IS NOT NULL;
    END IF;
END $$;

-- Safe retries for write actions (services/routes/idempotency.py). Idempotent; the same text is appended to the
-- consolidated schema file.
--
-- A request that carries an Idempotency-Key header stores its first successful response here under
-- (company, user, key). A repeat with the same key and the same request hash gets that response back; the same key
-- with a different request is refused. Retention: rows are only needed while a client may still retry, so rows older
-- than 7 days are removed for a user on that user's next keyed request; they can also be deleted at any time.
-- They hold response bodies (document details), so they stay tenant-scoped and are removed with the company or user.

CREATE TABLE IF NOT EXISTS idempotency_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL CHECK (char_length(idempotency_key) BETWEEN 1 AND 160),
    route TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_status INTEGER NOT NULL,
    response_body JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, user_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS ix_idempotency_keys_created ON idempotency_keys (tenant_id, user_id, created_at);

-- AG-03: agent identities, the agent tables of plan 5.6 and the hash-chained agent log (docs/specs/AG-03.md).
-- Idempotent; the same text is appended to the consolidated schema file, so a fresh build and an upgraded
-- database end the same. A fresh build runs this file a second time on top of the schema file.
--
-- 1. users gains the 'agent' role and an agent_key. An agent row belongs to a company, has no password hash and
--    no authenticator, and there is one per company and key.
-- 2. Eight tables: autonomy_policies, agent_lane_state, agent_runs, agent_actions, agent_action_events,
--    agent_review_batches, agent_supplier_levels, agent_jobs. Every row carries its company (tenant_id), except the
--    one platform row of autonomy_policies.
-- 3. agent_actions and agent_action_events are append-only (AGENT_LOG_APPEND_ONLY, as AG-01 for audit_logs) and
--    each keeps one hash chain per company: seq, prev_hash and row_hash. services/agents/ledger.py computes the
--    hash; the chain guard refuses a row that does not follow the company's last row (AGENT_LOG_CHAIN_BROKEN).
-- 4. autonomy_policies is append-only too: a change is a new version. The platform row holds the platform
--    ceilings of plan 4.7.
--
-- As with AG-01, the table owner can still disable a trigger; that is a database-permissions question.

-- The ALTER TABLEs on users take an ACCESS EXCLUSIVE lock. Give up after 5 seconds rather than queue
-- behind a long transaction and block every sign-in. LOCAL ends with the migration transaction.
SET LOCAL lock_timeout = '5s';

-- ------------------------------------------------------------------------------------------------ 1. agent users

ALTER TABLE users ADD COLUMN IF NOT EXISTS agent_key TEXT;

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('super_admin', 'local_admin', 'accountant', 'agent'));

-- The role-to-company rule was declared without a name, and Postgres called it users_check. Drop it only by that
-- name and only while it is that rule, then add it back with a name and with 'agent'.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint
               WHERE conrelid = 'users'::regclass AND conname = 'users_check'
                 AND pg_get_constraintdef(oid) LIKE '%super_admin%'
                 AND pg_get_constraintdef(oid) LIKE '%tenant_id IS NULL%') THEN
        ALTER TABLE users DROP CONSTRAINT users_check;
    END IF;
END $$;
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_tenant_check;
ALTER TABLE users ADD CONSTRAINT users_role_tenant_check CHECK (
    (role = 'super_admin' AND tenant_id IS NULL)
    OR (role IN ('local_admin', 'accountant', 'agent') AND tenant_id IS NOT NULL));

-- An agent cannot sign in: no password hash and no authenticator, whatever code path writes the row.
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_agent_identity_check;
ALTER TABLE users ADD CONSTRAINT users_agent_identity_check CHECK (
    (role = 'agent') = (agent_key IS NOT NULL)
    AND (role <> 'agent' OR (password_hash IS NULL AND totp_secret_enc IS NULL AND NOT totp_enabled
                             AND agent_key ~ '^[a-z][a-z_]{0,31}$')));
CREATE UNIQUE INDEX IF NOT EXISTS uq_users_agent_key ON users (tenant_id, agent_key) WHERE agent_key IS NOT NULL;

-- ------------------------------------------------------------------------------------------------ guards

CREATE OR REPLACE FUNCTION agent_log_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'AGENT_LOG_APPEND_ONLY: % rows cannot be changed or removed (%)', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              HINT = 'Append instead: an agent_action_events row for what happened, or a new autonomy_policies version.';
END;
$$;

-- Each company has one chain per log table. The row must follow the company's last row: seq is one more, and
-- prev_hash is that row's row_hash (64 zeros for the first). The lock is the one services/agents/ledger.py takes
-- before it reads the last row, so two writers queue instead of forking the chain.
CREATE OR REPLACE FUNCTION agent_log_chain_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    last_seq BIGINT;
    last_hash TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('agent_log:' || NEW.tenant_id::text, 0));
    EXECUTE format('SELECT seq, row_hash FROM %I.%I WHERE tenant_id = $1 ORDER BY seq DESC LIMIT 1',
                   TG_TABLE_SCHEMA, TG_TABLE_NAME)
        INTO last_seq, last_hash USING NEW.tenant_id;
    IF NEW.seq IS DISTINCT FROM COALESCE(last_seq, 0) + 1
       OR NEW.prev_hash IS DISTINCT FROM COALESCE(last_hash, repeat('0', 64)) THEN
        RAISE EXCEPTION 'AGENT_LOG_CHAIN_BROKEN: a % row must follow row % of its company''s chain',
                        TG_TABLE_NAME, COALESCE(last_seq, 0)
            USING ERRCODE = 'check_violation', HINT = 'Append through services/agents/ledger.py.';
    END IF;
    RETURN NEW;
END;
$$;

-- ------------------------------------------------------------------------------------------------ 2. tables

-- Versioned autonomy settings. tenant_id NULL is the platform row (the ceilings only the platform admin edits).
-- The active version is the highest one whose effective_from has passed. created_at is when it was saved.
CREATE TABLE IF NOT EXISTS autonomy_policies (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID REFERENCES tenants(id) ON DELETE RESTRICT,
    version        INTEGER NOT NULL CHECK (version >= 1),
    lanes          JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(lanes) = 'object'),
    settings       JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(settings) = 'object'),
    note           TEXT CHECK (note IS NULL OR char_length(note) <= 2000),
    created_by     UUID REFERENCES users(id) ON DELETE RESTRICT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    effective_from TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (effective_from >= created_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_autonomy_policies_company_version
    ON autonomy_policies (tenant_id, version) WHERE tenant_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_autonomy_policies_platform_version
    ON autonomy_policies (version) WHERE tenant_id IS NULL;

-- Per company and lane: paused, or on full review for its next N items. lane '*' is the company's stop switch.
CREATE TABLE IF NOT EXISTS agent_lane_state (
    tenant_id             UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    lane                  TEXT NOT NULL CHECK (lane = '*' OR lane ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$'),
    paused                BOOLEAN NOT NULL DEFAULT FALSE,
    paused_reason         TEXT CHECK (paused_reason IS NULL OR char_length(paused_reason) <= 2000),
    paused_by             UUID,
    paused_at             TIMESTAMPTZ,
    full_review_remaining INTEGER NOT NULL DEFAULT 0 CHECK (full_review_remaining >= 0),
    full_review_reason    TEXT CHECK (full_review_reason IS NULL OR char_length(full_review_reason) <= 2000),
    updated_by            UUID,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, lane),
    FOREIGN KEY (paused_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (paused_by),
    FOREIGN KEY (updated_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (updated_by),
    CHECK (NOT paused OR (paused_reason IS NOT NULL AND paused_at IS NOT NULL))
);

-- Queued and scheduled agent work (AG-08). pending_jobs, the extraction queue, is left alone.
CREATE TABLE IF NOT EXISTS agent_jobs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_key       TEXT NOT NULL CHECK (agent_key ~ '^[a-z][a-z_]{0,31}$'),
    job_type        TEXT NOT NULL CHECK (char_length(job_type) BETWEEN 1 AND 100),
    subject_type    TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id      TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(payload) = 'object'),
    status          TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    run_after       TIMESTAMPTZ NOT NULL DEFAULT now(),
    attempts        INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts    INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    claim_token     UUID,
    claimed_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    last_error_code TEXT CHECK (last_error_code IS NULL OR char_length(last_error_code) <= 100),
    dedupe_key      TEXT CHECK (dedupe_key IS NULL OR char_length(dedupe_key) BETWEEN 1 AND 200),
    created_by      UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (created_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (created_by),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_jobs_due ON agent_jobs (run_after) WHERE status = 'queued';
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_jobs_open_dedupe
    ON agent_jobs (tenant_id, dedupe_key) WHERE dedupe_key IS NOT NULL AND status IN ('queued', 'running');

-- One row per agent run: which agent, why it ran, on what, in which mode, with which model and how many tokens.
CREATE TABLE IF NOT EXISTS agent_runs (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    agent_key          TEXT NOT NULL CHECK (agent_key ~ '^[a-z][a-z_]{0,31}$'),
    agent_user_id      UUID NOT NULL,
    job_id             UUID,
    trigger_kind       TEXT NOT NULL CHECK (char_length(trigger_kind) BETWEEN 1 AND 100),
    subject_type       TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id         TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    mode               TEXT NOT NULL CHECK (mode IN ('shadow', 'live')),
    model              TEXT,
    provider           TEXT,
    prompt_fingerprint TEXT,
    input_tokens       INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
    output_tokens      INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
    status             TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'succeeded', 'failed', 'cancelled')),
    error_code         TEXT CHECK (error_code IS NULL OR char_length(error_code) <= 100),
    started_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at        TIMESTAMPTZ,
    UNIQUE (id, tenant_id),
    FOREIGN KEY (agent_user_id, tenant_id) REFERENCES users(id, tenant_id),
    FOREIGN KEY (job_id, tenant_id) REFERENCES agent_jobs(id, tenant_id) ON DELETE SET NULL (job_id),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL)),
    CHECK ((status = 'running') = (finished_at IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_runs_company_started ON agent_runs (tenant_id, started_at DESC);

-- One row per proposed action. Append-only and hash-chained per company.
CREATE TABLE IF NOT EXISTS agent_actions (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id      UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    seq            BIGINT NOT NULL CHECK (seq >= 1),
    prev_hash      TEXT NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    row_hash       TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
    run_id         UUID,
    actor_id       UUID,
    actor_role     TEXT NOT NULL CHECK (actor_role IN ('local_admin', 'accountant', 'agent', 'system')),
    actor_name     TEXT NOT NULL CHECK (char_length(actor_name) BETWEEN 1 AND 200),
    agent_key      TEXT CHECK (agent_key IS NULL OR agent_key ~ '^[a-z][a-z_]{0,31}$'),
    action         TEXT NOT NULL CHECK (action ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    effect_class   TEXT NOT NULL CHECK (effect_class IN ('read', 'draft', 'status', 'ledger', 'external', 'config')),
    mode           TEXT NOT NULL CHECK (mode IN ('shadow', 'live')),
    subject_type   TEXT CHECK (subject_type IS NULL OR char_length(subject_type) BETWEEN 1 AND 60),
    subject_id     TEXT CHECK (subject_id IS NULL OR char_length(subject_id) BETWEEN 1 AND 200),
    arguments      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(arguments) = 'object'),
    proposal       JSONB,
    evidence       JSONB NOT NULL DEFAULT '{}'::jsonb,
    tier           TEXT NOT NULL CHECK (tier IN ('tier1', 'tier2', 'tier3', 'never')),
    lane           TEXT CHECK (lane IS NULL OR lane ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$'),
    lane_owner_id  UUID,
    reasons        JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(reasons) = 'array'),
    policy_id      UUID REFERENCES autonomy_policies(id) ON DELETE RESTRICT,
    policy_version INTEGER CHECK (policy_version IS NULL OR policy_version >= 1),
    plan_hash      TEXT CHECK (plan_hash IS NULL OR char_length(plan_hash) BETWEEN 1 AND 128),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, seq),
    UNIQUE (id, tenant_id),
    FOREIGN KEY (run_id, tenant_id) REFERENCES agent_runs(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (actor_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (lane_owner_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    CHECK ((actor_role = 'system') = (actor_id IS NULL)),
    CHECK ((actor_role = 'agent') = (agent_key IS NOT NULL)),
    CHECK ((subject_type IS NULL) = (subject_id IS NULL)),
    CHECK ((policy_id IS NULL) = (policy_version IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_actions_subject ON agent_actions (tenant_id, subject_type, subject_id);
CREATE INDEX IF NOT EXISTS ix_agent_actions_company_created ON agent_actions (tenant_id, created_at);

-- What happened to an action. Append-only and hash-chained per company.
CREATE TABLE IF NOT EXISTS agent_action_events (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE RESTRICT,
    seq         BIGINT NOT NULL CHECK (seq >= 1),
    prev_hash   TEXT NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
    row_hash    TEXT NOT NULL CHECK (row_hash ~ '^[0-9a-f]{64}$'),
    action_id   UUID NOT NULL,
    event_type  TEXT NOT NULL CHECK (event_type IN ('approved', 'rejected', 'executed', 'sent', 'failed', 'sampled',
                                                   'reviewed', 'flagged', 'undone', 'expired', 'outcome_recorded',
                                                   'pack_built')),
    actor_id    UUID,
    actor_role  TEXT NOT NULL CHECK (actor_role IN ('local_admin', 'accountant', 'agent', 'system')),
    actor_name  TEXT NOT NULL CHECK (char_length(actor_name) BETWEEN 1 AND 200),
    reason      TEXT CHECK (reason IS NULL OR char_length(reason) <= 2000),
    detail      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(detail) = 'object'),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, seq),
    FOREIGN KEY (action_id, tenant_id) REFERENCES agent_actions(id, tenant_id) ON DELETE RESTRICT,
    FOREIGN KEY (actor_id, tenant_id) REFERENCES users(id, tenant_id) ON DELETE RESTRICT,
    CHECK ((actor_role = 'system') = (actor_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_agent_action_events_action ON agent_action_events (tenant_id, action_id);
-- An action is executed at most once, even when the runner retries after a crash (AG-04).
CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_action_events_executed
    ON agent_action_events (action_id) WHERE event_type = 'executed';

-- The daily batch of tier 2 actions: who reviews it, what was selected and why, and the seed of the random draw.
CREATE TABLE IF NOT EXISTS agent_review_batches (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    batch_date  DATE NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    reviewer_id UUID,
    counts      JSONB NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(counts) = 'object'),
    selection   JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(selection) = 'array'),
    draw_seed   TEXT CHECK (draw_seed IS NULL OR char_length(draw_seed) <= 200),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at   TIMESTAMPTZ,
    closed_by   UUID,
    UNIQUE (tenant_id, batch_date),
    FOREIGN KEY (reviewer_id, tenant_id) REFERENCES users(id, tenant_id),
    FOREIGN KEY (closed_by, tenant_id) REFERENCES users(id, tenant_id),
    CHECK ((status = 'closed') = (closed_at IS NOT NULL)),
    CHECK (status = 'open' OR closed_by IS NOT NULL)
);

-- The current level per supplier and action, with the reason and the date (AG-16).
CREATE TABLE IF NOT EXISTS agent_supplier_levels (
    tenant_id  UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    vendor_id  UUID NOT NULL,
    action     TEXT NOT NULL CHECK (action ~ '^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$'),
    level      INTEGER NOT NULL DEFAULT 0 CHECK (level >= 0),
    reason     TEXT NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 2000),
    changed_by UUID,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, vendor_id, action),
    FOREIGN KEY (vendor_id, tenant_id) REFERENCES vendors(id, tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (changed_by, tenant_id) REFERENCES users(id, tenant_id) ON DELETE SET NULL (changed_by)
);

-- ------------------------------------------------------------------------------------------------ 3. triggers

DROP TRIGGER IF EXISTS agent_actions_chain_guard ON agent_actions;
CREATE TRIGGER agent_actions_chain_guard BEFORE INSERT ON agent_actions
    FOR EACH ROW EXECUTE FUNCTION agent_log_chain_guard();
DROP TRIGGER IF EXISTS agent_actions_append_only_row ON agent_actions;
CREATE TRIGGER agent_actions_append_only_row BEFORE UPDATE OR DELETE ON agent_actions
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS agent_actions_append_only_truncate ON agent_actions;
CREATE TRIGGER agent_actions_append_only_truncate BEFORE TRUNCATE ON agent_actions
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

DROP TRIGGER IF EXISTS agent_action_events_chain_guard ON agent_action_events;
CREATE TRIGGER agent_action_events_chain_guard BEFORE INSERT ON agent_action_events
    FOR EACH ROW EXECUTE FUNCTION agent_log_chain_guard();
DROP TRIGGER IF EXISTS agent_action_events_append_only_row ON agent_action_events;
CREATE TRIGGER agent_action_events_append_only_row BEFORE UPDATE OR DELETE ON agent_action_events
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS agent_action_events_append_only_truncate ON agent_action_events;
CREATE TRIGGER agent_action_events_append_only_truncate BEFORE TRUNCATE ON agent_action_events
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

DROP TRIGGER IF EXISTS autonomy_policies_append_only_row ON autonomy_policies;
CREATE TRIGGER autonomy_policies_append_only_row BEFORE UPDATE OR DELETE ON autonomy_policies
    FOR EACH ROW EXECUTE FUNCTION agent_log_append_only();
DROP TRIGGER IF EXISTS autonomy_policies_append_only_truncate ON autonomy_policies;
CREATE TRIGGER autonomy_policies_append_only_truncate BEFORE TRUNCATE ON autonomy_policies
    FOR EACH STATEMENT EXECUTE FUNCTION agent_log_append_only();

-- ------------------------------------------------------------------------------------------------ 4. platform row

-- The platform ceilings of plan 4.7: the amount ceiling, the small-items ceiling and the lowest sample rate
-- (1 in 10). Money is a decimal string, never a float. Inserted once.
INSERT INTO autonomy_policies (tenant_id, version, settings, note)
SELECT NULL, 1,
       '{"amountCeiling": "5000.00", "smallItemsCeiling": "300.00", "sampleFloorOneIn": 10}'::jsonb,
       'Platform ceilings: the defaults of plan 4.7 (AG-03).'
WHERE NOT EXISTS (SELECT 1 FROM autonomy_policies WHERE tenant_id IS NULL);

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
