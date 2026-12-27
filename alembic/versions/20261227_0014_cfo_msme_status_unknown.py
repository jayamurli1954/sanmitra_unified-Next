"""MitraCFO: allow unknown MSME status on supplier bills.

Revision ID: 20261227_0014
Revises: 20261226_0013
Create Date: 2026-12-27

Purpose: virtual_cfo.financial_snapshot_items.is_msme was BOOLEAN NOT NULL
DEFAULT FALSE, so a supplier whose MSME status the source never declared was
stored as "not MSME". The column now allows NULL, meaning "unknown", so MSME
payment-deadline (43B(h)) checks can tell "declared no" from "not provided".
Affected tables: virtual_cfo.financial_snapshot_items (one column constraint).
Tenant impact: none; no rows are read, moved or rewritten on upgrade.
Backfill: none. Existing FALSE values are left as they are; rows written by
earlier ERP syncs may in fact mean "unknown".
Rollback: downgrade turns NULL back into FALSE and restores NOT NULL DEFAULT FALSE.
Destructive risk: low. Downgrade loses the unknown/false distinction.
Validation: tests/test_mitra_cfo_msme.py and Alembic compile checks.
"""

from alembic import op


revision = "20261227_0014"
down_revision = "20261226_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items ALTER COLUMN is_msme DROP NOT NULL;")
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items ALTER COLUMN is_msme DROP DEFAULT;")
    op.execute(
        "COMMENT ON COLUMN virtual_cfo.financial_snapshot_items.is_msme IS "
        "'TRUE or FALSE when the source declares MSME status; NULL when it is unknown.';"
    )


def downgrade() -> None:
    # The table has FORCE ROW LEVEL SECURITY, which also applies to its owner, so an
    # UPDATE run without a tenant context would match no rows. Lift FORCE for the
    # backfill only; this runs inside the migration transaction and FORCE is restored.
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items NO FORCE ROW LEVEL SECURITY;")
    op.execute("UPDATE virtual_cfo.financial_snapshot_items SET is_msme = FALSE WHERE is_msme IS NULL;")
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items FORCE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items ALTER COLUMN is_msme SET DEFAULT FALSE;")
    op.execute("ALTER TABLE virtual_cfo.financial_snapshot_items ALTER COLUMN is_msme SET NOT NULL;")
