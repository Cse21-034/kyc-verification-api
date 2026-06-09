"""KYC foundation tables and users.account_id

Revision ID: a3f82c91d470
Revises:
Create Date: 2026-06-09

Creates:
  - accounts
  - api_keys
  - verification_sessions
  - verifications
  - audit_logs
  Alters:
  - users.account_id (nullable FK → accounts.id)

UUID columns use sa.String(36) so the migration runs cleanly on both
SQLite (dev) and PostgreSQL (production).  The ORM models use
postgresql.UUID(as_uuid=True) which SQLAlchemy maps correctly at runtime.
"""

from alembic import op
import sqlalchemy as sa

revision = "a3f82c91d470"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    # ------------------------------------------------------------------
    # accounts
    # ------------------------------------------------------------------
    op.create_table(
        "accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("country", sa.String(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("active", "suspended", "closed", name="accountstatus"),
            nullable=False,
            server_default="active",
        ),
        sa.Column("trial_ends_at", sa.DateTime(), nullable=True),
        sa.Column(
            "plan",
            sa.Enum("trial", "starter", "growth", "enterprise", name="accountplan"),
            nullable=False,
            server_default="trial",
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )

    # ------------------------------------------------------------------
    # api_keys
    # ------------------------------------------------------------------
    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), nullable=False),
        sa.Column("public_key", sa.String(), unique=True, nullable=False),
        sa.Column("secret_hash", sa.String(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum("live", "test", name="apikeymode"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("active", "revoked", name="apikeystatus"),
            nullable=False,
            server_default="active",
        ),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )
    if not is_sqlite:
        op.create_foreign_key("fk_api_keys_account_id", "api_keys", "accounts", ["account_id"], ["id"])

    # ------------------------------------------------------------------
    # verification_sessions
    # ------------------------------------------------------------------
    op.create_table(
        "verification_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), nullable=False),
        sa.Column(
            "status",
            sa.Enum("open", "submitted", "expired", name="sessionstatus"),
            nullable=False,
            server_default="open",
        ),
        sa.Column("token_hash", sa.String(), unique=True, nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )
    if not is_sqlite:
        op.create_foreign_key(
            "fk_verification_sessions_account_id",
            "verification_sessions", "accounts",
            ["account_id"], ["id"],
        )

    # ------------------------------------------------------------------
    # verifications
    # ------------------------------------------------------------------
    op.create_table(
        "verifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), nullable=False),
        sa.Column("account_id", sa.String(36), nullable=False),
        sa.Column("doc_type", sa.String(), nullable=True),
        sa.Column("country", sa.String(), nullable=True),
        sa.Column("ocr_result", sa.JSON(), nullable=True),
        sa.Column("face_score", sa.Float(), nullable=True),
        sa.Column(
            "decision",
            sa.Enum("approved", "rejected", "review", name="verificationdecision"),
            nullable=True,
        ),
        sa.Column("reason_codes", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )
    if not is_sqlite:
        op.create_foreign_key(
            "fk_verifications_session_id",
            "verifications", "verification_sessions",
            ["session_id"], ["id"],
        )
        op.create_foreign_key(
            "fk_verifications_account_id",
            "verifications", "accounts",
            ["account_id"], ["id"],
        )

    # ------------------------------------------------------------------
    # audit_logs
    # ------------------------------------------------------------------
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(36), nullable=True),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("(CURRENT_TIMESTAMP)")),
    )
    if not is_sqlite:
        op.create_foreign_key(
            "fk_audit_logs_account_id",
            "audit_logs", "accounts",
            ["account_id"], ["id"],
            ondelete="SET NULL",
        )

    # ------------------------------------------------------------------
    # users.account_id  (nullable — existing rows get NULL)
    # ------------------------------------------------------------------
    op.add_column("users", sa.Column("account_id", sa.String(36), nullable=True))
    if not is_sqlite:
        op.create_foreign_key("fk_users_account_id", "users", "accounts", ["account_id"], ["id"])


def downgrade() -> None:
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"

    if not is_sqlite:
        op.drop_constraint("fk_users_account_id", "users", type_="foreignkey")
    op.drop_column("users", "account_id")

    if not is_sqlite:
        op.drop_constraint("fk_audit_logs_account_id", "audit_logs", type_="foreignkey")
        op.drop_constraint("fk_verifications_account_id", "verifications", type_="foreignkey")
        op.drop_constraint("fk_verifications_session_id", "verifications", type_="foreignkey")
        op.drop_constraint("fk_verification_sessions_account_id", "verification_sessions", type_="foreignkey")
        op.drop_constraint("fk_api_keys_account_id", "api_keys", type_="foreignkey")

    op.drop_table("audit_logs")
    op.drop_table("verifications")
    op.drop_table("verification_sessions")
    op.drop_table("api_keys")
    op.drop_table("accounts")

    if not is_sqlite:
        sa.Enum(name="accountstatus").drop(op.get_bind())
        sa.Enum(name="accountplan").drop(op.get_bind())
        sa.Enum(name="apikeymode").drop(op.get_bind())
        sa.Enum(name="apikeystatus").drop(op.get_bind())
        sa.Enum(name="sessionstatus").drop(op.get_bind())
        sa.Enum(name="verificationdecision").drop(op.get_bind())
