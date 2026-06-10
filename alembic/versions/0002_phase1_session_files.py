"""Phase 1 — add file-tracking columns to verification_sessions

Revision ID: b5c73e2f8a19
Revises:     a3f82c91d470
Create Date: 2026-06-09

Adds six nullable columns to verification_sessions so the session row tracks
uploaded file paths and the retention-expiry timestamp.  All columns are
nullable; existing rows get NULL and remain valid.

Columns added:
  doc_type          String  — caller-supplied document type hint
  document_path     String  — relative path from KYC storage root (live mode only)
  selfie_path       String  — relative path from KYC storage root (live mode only)
  document_filename String  — original upload filename (always set; drives test-mode hint)
  selfie_filename   String  — original upload filename (always set)
  files_expire_at   DateTime — when raw images may be purged (set by upload handler)

No new tables.  Applies cleanly on both SQLite (dev) and PostgreSQL (production).
render_as_batch=True is already set in alembic/env.py for SQLite compatibility.
"""

from alembic import op
import sqlalchemy as sa

revision      = "b5c73e2f8a19"
down_revision = "a3f82c91d470"
branch_labels = None
depends_on    = None


def upgrade() -> None:
    with op.batch_alter_table("verification_sessions") as batch_op:
        batch_op.add_column(sa.Column("doc_type",           sa.String(), nullable=True))
        batch_op.add_column(sa.Column("document_path",      sa.String(), nullable=True))
        batch_op.add_column(sa.Column("selfie_path",        sa.String(), nullable=True))
        batch_op.add_column(sa.Column("document_filename",  sa.String(), nullable=True))
        batch_op.add_column(sa.Column("selfie_filename",    sa.String(), nullable=True))
        batch_op.add_column(sa.Column("files_expire_at",    sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("verification_sessions") as batch_op:
        batch_op.drop_column("files_expire_at")
        batch_op.drop_column("selfie_filename")
        batch_op.drop_column("document_filename")
        batch_op.drop_column("selfie_path")
        batch_op.drop_column("document_path")
        batch_op.drop_column("doc_type")
