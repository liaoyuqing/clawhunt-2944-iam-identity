"""SQLAlchemy 2.0 models for users, user_sites and user_identities."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

PRIMARY_SITE_PREDICATE = "is_primary AND left_at IS NULL AND deleted_at IS NULL"
ACTIVE_MEMBERSHIP_PREDICATE = "left_at IS NULL AND deleted_at IS NULL"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class AuditMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class User(AuditMixin, Base):
    __tablename__ = "users"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    login_name: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    mobile_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    mobile_key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    mobile_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    email_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'invited'"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    __table_args__ = (
        CheckConstraint("login_name ~ '^[a-z0-9_]{4,32}$'", name="login_name_format"),
        CheckConstraint("mobile_key_version >= 1", name="mobile_key_version_positive"),
        CheckConstraint("token_version >= 0", name="token_version_non_negative"),
        CheckConstraint(
            "status IN ('invited', 'active', 'locked', 'disabled')", name="status_known"
        ),
        Index("uq_users_login_name", "login_name", unique=True),
        Index("uq_users_org_mobile_hash", "org_id", "mobile_hash", unique=True),
        Index("ix_users_site_id", "site_id"),
        Index("ix_users_org_status", "org_id", "status"),
    )


class UserSite(AuditMixin, Base):
    __tablename__ = "user_sites"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("(NOT is_primary) OR (left_at IS NULL)", name="primary_requires_membership"),
        Index(
            "uq_user_sites_primary_active",
            "user_id",
            unique=True,
            postgresql_where=text(PRIMARY_SITE_PREDICATE),
        ),
        Index(
            "uq_user_sites_active_membership",
            "user_id",
            "site_id",
            unique=True,
            postgresql_where=text(ACTIVE_MEMBERSHIP_PREDICATE),
        ),
        Index("ix_user_sites_site_id", "site_id"),
    )


class UserIdentity(AuditMixin, Base):
    __tablename__ = "user_identities"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    corp_id: Mapped[str] = mapped_column(String(64), nullable=False)
    external_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    bound_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("provider IN ('wecom', 'feishu')", name="provider_known"),
        UniqueConstraint(
            "provider", "corp_id", "external_user_id", name="uq_user_identities_external"
        ),
        Index("ix_user_identities_user_id", "user_id"),
    )
