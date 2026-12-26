"""MitraCFO virtual_cfo schema: 7 additive tenant-isolated tables with RLS.

Revision ID: 20261226_0013
Revises: 20260910_0012
Create Date: 2026-12-26

Purpose: add the read-only MitraCFO persistence schema (financial uploads,
snapshot items, validation issues, warning signals, management actions,
action history, and compliance obligations) in an isolated `virtual_cfo`
schema with PostgreSQL Row-Level Security.
Affected tables: virtual_cfo.* (all new; zero existing tables modified).
Tenant impact: additive; strictly tenant_id-scoped with RLS.
Backfill: none required.
Rollback: DROP SCHEMA IF EXISTS virtual_cfo CASCADE;
Destructive risk: no (additive schema and tables only).
Validation: tests/test_mitra_cfo_phase1.py and Alembic compile checks.
"""

from alembic import op


revision = "20261226_0013"
down_revision = "20260910_0012"
branch_labels = None
depends_on = None

_RLS_TABLES = (
    "financial_uploads",
    "financial_snapshot_items",
    "financial_validation_issues",
    "cfo_warning_signals",
    "cfo_management_actions",
    "cfo_action_history",
    "cfo_compliance_obligations",
)


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS virtual_cfo;")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.financial_uploads (
            id UUID PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            app_key VARCHAR(50) NOT NULL DEFAULT 'mitracfo',
            company_id VARCHAR(120),
            company_name VARCHAR(200) NOT NULL,
            source_type VARCHAR(32) NOT NULL DEFAULT 'manual_xlsx'
                CHECK (source_type IN ('manual_xlsx', 'csv_import', 'api_sync')),
            file_name VARCHAR(255) NOT NULL,
            file_sha256 CHAR(64) NOT NULL,
            as_of_date DATE NOT NULL,
            financial_year_start DATE NOT NULL,
            currency VARCHAR(8) NOT NULL DEFAULT 'INR',
            cash_and_bank NUMERIC(18, 2)
                CHECK (cash_and_bank IS NULL OR cash_and_bank NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            income_fytd NUMERIC(18, 2)
                CHECK (income_fytd IS NULL OR income_fytd NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            expense_fytd NUMERIC(18, 2)
                CHECK (expense_fytd IS NULL OR expense_fytd NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            ar_control_total NUMERIC(18, 2)
                CHECK (ar_control_total IS NULL OR ar_control_total NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            ap_control_total NUMERIC(18, 2)
                CHECK (ap_control_total IS NULL OR ap_control_total NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            validation_status VARCHAR(24) NOT NULL DEFAULT 'valid'
                CHECK (validation_status IN ('valid', 'valid_with_warnings', 'rejected')),
            snapshot_payload JSONB,
            created_by_user_id VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS ix_vcfo_uploads_tenant_created
            ON virtual_cfo.financial_uploads (tenant_id, created_at DESC);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.financial_snapshot_items (
            id BIGSERIAL PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            upload_id UUID NOT NULL REFERENCES virtual_cfo.financial_uploads(id) ON DELETE CASCADE,
            side VARCHAR(16) NOT NULL CHECK (side IN ('receivables', 'payables')),
            party VARCHAR(200) NOT NULL,
            bill_no VARCHAR(100) NOT NULL,
            bill_date DATE NOT NULL,
            due_date DATE,
            due_date_status VARCHAR(16) NOT NULL DEFAULT 'known'
                CHECK (due_date_status IN ('known', 'unknown')),
            pending_amount NUMERIC(18, 2) NOT NULL
                CHECK (pending_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            original_amount NUMERIC(18, 2)
                CHECK (original_amount IS NULL OR original_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            paid_amount NUMERIC(18, 2)
                CHECK (paid_amount IS NULL OR paid_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            is_msme BOOLEAN NOT NULL DEFAULT FALSE,
            source_sheet VARCHAR(64),
            source_row INTEGER
        );
        CREATE INDEX IF NOT EXISTS ix_vcfo_items_tenant_upload
            ON virtual_cfo.financial_snapshot_items (tenant_id, upload_id);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.financial_validation_issues (
            id BIGSERIAL PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            upload_id UUID NOT NULL REFERENCES virtual_cfo.financial_uploads(id) ON DELETE CASCADE,
            severity VARCHAR(16) NOT NULL CHECK (severity IN ('error', 'warning')),
            code VARCHAR(64) NOT NULL,
            sheet_name VARCHAR(64),
            row_number INTEGER,
            field_name VARCHAR(64),
            message TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_vcfo_issues_tenant_upload
            ON virtual_cfo.financial_validation_issues (tenant_id, upload_id);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.cfo_warning_signals (
            id UUID PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            upload_id UUID NOT NULL REFERENCES virtual_cfo.financial_uploads(id) ON DELETE CASCADE,
            signal_key VARCHAR(120) NOT NULL,
            category VARCHAR(48) NOT NULL,
            severity VARCHAR(16) NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low')),
            title VARCHAR(240) NOT NULL,
            explanation TEXT NOT NULL,
            observed_value TEXT,
            threshold_value TEXT,
            status VARCHAR(24) NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'acknowledged', 'resolved', 'dismissed')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, upload_id, signal_key)
        );
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.cfo_management_actions (
            id UUID PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            upload_id UUID REFERENCES virtual_cfo.financial_uploads(id) ON DELETE SET NULL,
            warning_id UUID REFERENCES virtual_cfo.cfo_warning_signals(id) ON DELETE SET NULL,
            action_key VARCHAR(120) NOT NULL,
            title VARCHAR(240) NOT NULL,
            owner_role VARCHAR(64) NOT NULL DEFAULT 'analyst',
            due_date DATE,
            status VARCHAR(24) NOT NULL DEFAULT 'proposed'
                CHECK (status IN ('proposed', 'approved', 'in_progress', 'completed', 'rejected', 'superseded')),
            expected_impact_amount NUMERIC(18, 2)
                CHECK (expected_impact_amount IS NULL OR expected_impact_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            currency VARCHAR(8) NOT NULL DEFAULT 'INR',
            verification_note TEXT,
            created_by_user_id VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS ix_vcfo_actions_tenant_status
            ON virtual_cfo.cfo_management_actions (tenant_id, status);
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.cfo_action_history (
            id BIGSERIAL PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            action_id UUID NOT NULL REFERENCES virtual_cfo.cfo_management_actions(id) ON DELETE CASCADE,
            previous_status VARCHAR(24),
            new_status VARCHAR(24) NOT NULL,
            note TEXT,
            changed_by_user_id VARCHAR(64),
            changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS virtual_cfo.cfo_compliance_obligations (
            id UUID PRIMARY KEY,
            tenant_id VARCHAR(64) NOT NULL,
            obligation_key VARCHAR(120) NOT NULL,
            category VARCHAR(32) NOT NULL,
            title VARCHAR(240) NOT NULL,
            authority_or_form VARCHAR(120),
            period_label VARCHAR(64),
            applicability_status VARCHAR(32) NOT NULL DEFAULT 'pending_qualification'
                CHECK (applicability_status IN ('applicable', 'not_applicable', 'pending_qualification')),
            due_date DATE,
            status VARCHAR(32) NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'in_preparation', 'pending_ca_review', 'filed_verified', 'waived_documented', 'not_applicable')),
            estimated_exposure_amount NUMERIC(18, 2)
                CHECK (estimated_exposure_amount IS NULL OR estimated_exposure_amount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)),
            currency VARCHAR(8) NOT NULL DEFAULT 'INR',
            qualified_reviewer_note TEXT,
            evidence_reference TEXT,
            created_by_user_id VARCHAR(64),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, obligation_key)
        );
        """
    )

    for tbl in _RLS_TABLES:
        op.execute(
            f"""
            ALTER TABLE virtual_cfo.{tbl} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE virtual_cfo.{tbl} FORCE ROW LEVEL SECURITY;
            DROP POLICY IF EXISTS vcfo_tenant_isolation ON virtual_cfo.{tbl};
            CREATE POLICY vcfo_tenant_isolation ON virtual_cfo.{tbl}
                USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), ''))
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), ''));
            """
        )


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS virtual_cfo CASCADE;")
