"""Baseline IAM tables: users, user_sites, user_identities.

Revision ID: 0001
Revises:
Create Date: 2026-12-02
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=True),
        sa.Column("login_name", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("mobile_encrypted", sa.Text(), nullable=False),
        sa.Column("mobile_key_version", sa.Integer(), nullable=False),
        sa.Column("mobile_hash", sa.String(length=64), nullable=False),
        sa.Column("email_encrypted", sa.Text(), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("must_change_password", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("totp_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'invited'"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("login_name ~ '^[a-z0-9_]{4,32}$'", name="ck_users_login_name_format"),
        sa.CheckConstraint("mobile_key_version >= 1", name="ck_users_mobile_key_version_positive"),
        sa.CheckConstraint("token_version >= 0", name="ck_users_token_version_non_negative"),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'locked', 'disabled')", name="ck_users_status_known"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_index("uq_users_login_name", "users", ["login_name"], unique=True)
    op.create_index(
        "uq_users_org_mobile_hash", "users", ["org_id", "mobile_hash"], unique=True
    )
    op.create_index("ix_users_site_id", "users", ["site_id"], unique=False)
    op.create_index("ix_users_org_status", "users", ["org_id", "status"], unique=False)

    op.create_table(
        "user_sites",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("site_id", sa.Uuid(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("joined_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("left_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(NOT is_primary) OR (left_at IS NULL)", name="ck_user_sites_primary_requires_membership"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_sites_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_user_sites"),
    )
    op.create_index(
        "uq_user_sites_primary_active",
        "user_sites",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_primary AND left_at IS NULL AND deleted_at IS NULL"),
    )
    op.create_index(
        "uq_user_sites_active_membership",
        "user_sites",
        ["user_id", "site_id"],
        unique=True,
        postgresql_where=sa.text("left_at IS NULL AND deleted_at IS NULL"),
    )
    op.create_index("ix_user_sites_site_id", "user_sites", ["site_id"], unique=False)

    op.create_table(
        "user_identities",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("corp_id", sa.String(length=64), nullable=False),
        sa.Column("external_user_id", sa.String(length=128), nullable=False),
        sa.Column("bound_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("provider IN ('wecom', 'feishu')", name="ck_user_identities_provider_known"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_identities_user_id_users"),
        sa.PrimaryKeyConstraint("id", name="pk_user_identities"),
        sa.UniqueConstraint(
            "provider", "corp_id", "external_user_id", name="uq_user_identities_external"
        ),
    )
    op.create_index("ix_user_identities_user_id", "user_identities", ["user_id"], unique=False)

    op.execute(
        """
        CREATE FUNCTION set_updated_at() RETURNS trigger AS $$
        BEGIN
            NEW.updated_at = clock_timestamp();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in ("users", "user_sites", "user_identities"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table}"
            " FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )


def downgrade() -> None:
    for table in ("users", "user_sites", "user_identities"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
    op.drop_index("ix_user_identities_user_id", table_name="user_identities")
    op.drop_table("user_identities")
    op.drop_index("ix_user_sites_site_id", table_name="user_sites")
    op.drop_index("uq_user_sites_active_membership", table_name="user_sites")
    op.drop_index("uq_user_sites_primary_active", table_name="user_sites")
    op.drop_table("user_sites")
    op.drop_index("ix_users_org_status", table_name="users")
    op.drop_index("ix_users_site_id", table_name="users")
    op.drop_index("uq_users_org_mobile_hash", table_name="users")
    op.drop_index("uq_users_login_name", table_name="users")
    op.drop_table("users")
