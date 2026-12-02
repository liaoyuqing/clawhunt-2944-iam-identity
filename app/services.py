"""Account services: provisioning, site membership, identities, status changes."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.crypto import MobileCipher
from app.enums import ActorRole, IdentityProvider, UserStatus
from app.errors import (
    DuplicateAccount,
    IdentityConflict,
    LoginNameInvalid,
    PrimarySiteConflict,
    PrimarySiteRequired,
)
from app.models import User, UserIdentity, UserSite
from app.state_machine import Transition, resolve_transition

LOGIN_NAME_PATTERN = re.compile(r"^[a-z0-9_]{4,32}$")

_DUPLICATE_HINTS = {
    "uq_users_login_name": "login_name already exists in the group",
    "uq_users_org_mobile_hash": "mobile number is already bound to another account in this org",
}


def normalize_login_name(raw: str) -> str:
    if not isinstance(raw, str) or not LOGIN_NAME_PATTERN.match(raw):
        raise LoginNameInvalid("login_name must match ^[a-z0-9_]{4,32}$")
    return raw


def provision_user(
    session: Session,
    *,
    org_id: uuid.UUID,
    login_name: str,
    display_name: str,
    mobile: str,
    cipher: MobileCipher,
    site_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    status: UserStatus | str = UserStatus.INVITED,
) -> User:
    account = User(
        org_id=org_id,
        site_id=site_id,
        login_name=normalize_login_name(login_name),
        display_name=display_name,
        mobile_encrypted="",
        mobile_key_version=1,
        mobile_hash="",
        status=UserStatus(status).value,
        created_by=created_by,
    )
    sealed = cipher.seal(mobile)
    account.mobile_encrypted = sealed.ciphertext
    account.mobile_key_version = sealed.key_version
    account.mobile_hash = cipher.fingerprint(mobile)
    session.add(account)
    try:
        session.flush()
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        hint = _DUPLICATE_HINTS.get(constraint or "", "user row violates a unique constraint")
        raise DuplicateAccount(hint, constraint=constraint) from exc
    return account


def assign_primary_site(
    session: Session,
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    joined_at: datetime | None = None,
) -> UserSite:
    existing = session.execute(
        select(UserSite.id).where(
            UserSite.user_id == user_id,
            UserSite.is_primary.is_(True),
            UserSite.left_at.is_(None),
            UserSite.deleted_at.is_(None),
        )
    ).first()
    if existing is not None:
        raise PrimarySiteConflict(
            "user already has an active primary site", user_id=str(user_id)
        )
    row = UserSite(
        user_id=user_id,
        org_id=org_id,
        site_id=site_id,
        is_primary=True,
        joined_at=joined_at or datetime.now(timezone.utc),
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        raise PrimarySiteConflict(
            "user already has an active primary site", user_id=str(user_id)
        ) from exc
    user = session.get(User, user_id)
    if user is not None:
        user.site_id = site_id
        session.flush()
    return row


def leave_site(
    session: Session,
    *,
    user_site_id: uuid.UUID,
    left_at: datetime | None = None,
) -> UserSite:
    row = session.get(UserSite, user_site_id)
    if row is None:
        raise LookupError("user site row not found")
    if row.is_primary:
        user = session.get(User, row.user_id)
        if user is not None:
            user.site_id = None
        row.is_primary = False
    row.left_at = left_at or datetime.now(timezone.utc)
    session.flush()
    return row


def transition_user(
    session: Session,
    user: User,
    target: UserStatus | str,
    *,
    actor_role: ActorRole | str | None = None,
    reason: str | None = None,
) -> Transition:
    outcome = resolve_transition(user.status, target, actor_role=actor_role, reason=reason)
    if outcome.target is UserStatus.ACTIVE and outcome.source is UserStatus.DISABLED:
        primary = session.execute(
            select(UserSite.id).where(
                UserSite.user_id == user.id,
                UserSite.is_primary.is_(True),
                UserSite.left_at.is_(None),
                UserSite.deleted_at.is_(None),
            )
        ).first()
        if primary is None:
            raise PrimarySiteRequired("re-enabled employee must keep one primary site")
    user.status = outcome.status.value
    user.token_version = user.token_version + outcome.token_version_delta
    session.flush()
    return outcome


def bind_identity(
    session: Session,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    provider: IdentityProvider | str,
    corp_id: str,
    external_user_id: str,
    bound_at: datetime | None = None,
) -> UserIdentity:
    row = UserIdentity(
        org_id=org_id,
        user_id=user_id,
        provider=str(IdentityProvider(provider).value),
        corp_id=corp_id,
        external_user_id=external_user_id,
        bound_at=bound_at or datetime.now(timezone.utc),
    )
    session.add(row)
    try:
        session.flush()
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        raise IdentityConflict(
            "this third-party identity is already bound", constraint=constraint
        ) from exc
    return row
