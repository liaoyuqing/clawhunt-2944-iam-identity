"""Pure user status machine.

invited -> active
active  <-> locked
active/locked -> disabled
disabled -> active     (system_admin only, a non-empty reason is mandatory)

Every guard lives in resolve_transition() so the same rules are shared by the
ORM service and the HTTP layer and can be unit tested without a database.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.enums import ActorRole, UserStatus
from app.errors import (
    InvalidTransition,
    ReasonRequired,
    StatusUnknown,
    TransitionForbidden,
)

TransitionKey = tuple[UserStatus, UserStatus]

LEGAL_TRANSITIONS: dict[TransitionKey, str] = {
    (UserStatus.INVITED, UserStatus.ACTIVE): "user.activate",
    (UserStatus.ACTIVE, UserStatus.LOCKED): "user.lock",
    (UserStatus.LOCKED, UserStatus.ACTIVE): "user.unlock",
    (UserStatus.ACTIVE, UserStatus.DISABLED): "user.disable",
    (UserStatus.LOCKED, UserStatus.DISABLED): "user.disable",
    (UserStatus.DISABLED, UserStatus.ACTIVE): "user.reactivate",
}

REASON_REQUIRED: frozenset[TransitionKey] = frozenset({(UserStatus.DISABLED, UserStatus.ACTIVE)})

ROLE_REQUIRED: dict[TransitionKey, ActorRole] = {
    (UserStatus.DISABLED, UserStatus.ACTIVE): ActorRole.SYSTEM_ADMIN,
}

TOKEN_REVOKING: frozenset[TransitionKey] = frozenset(
    {
        (UserStatus.ACTIVE, UserStatus.LOCKED),
        (UserStatus.LOCKED, UserStatus.ACTIVE),
        (UserStatus.ACTIVE, UserStatus.DISABLED),
        (UserStatus.LOCKED, UserStatus.DISABLED),
        (UserStatus.DISABLED, UserStatus.ACTIVE),
    }
)


@dataclass(frozen=True)
class Transition:
    source: UserStatus
    target: UserStatus
    status: UserStatus
    token_version_delta: int
    audit_action: str


def coerce_status(value: UserStatus | str) -> UserStatus:
    if isinstance(value, UserStatus):
        return value
    try:
        return UserStatus(value)
    except ValueError as exc:
        raise StatusUnknown(f"unknown user status: {value}") from exc


def coerce_role(value: ActorRole | str | None) -> ActorRole:
    if value is None:
        return ActorRole.SELF
    if isinstance(value, ActorRole):
        return value
    try:
        return ActorRole(value)
    except ValueError as exc:
        raise TransitionForbidden(f"unknown actor role: {value}") from exc


def allowed_targets(source: UserStatus | str) -> tuple[UserStatus, ...]:
    current = coerce_status(source)
    return tuple(target for (origin, target) in LEGAL_TRANSITIONS if origin is current)


def resolve_transition(
    source: UserStatus | str,
    target: UserStatus | str,
    *,
    actor_role: ActorRole | str | None = None,
    reason: str | None = None,
) -> Transition:
    origin = coerce_status(source)
    destination = coerce_status(target)
    key: TransitionKey = (origin, destination)
    if key not in LEGAL_TRANSITIONS:
        raise InvalidTransition(
            f"transition {origin.value} -> {destination.value} is not allowed",
            source=origin.value,
            target=destination.value,
        )
    required_role = ROLE_REQUIRED.get(key)
    if required_role is not None:
        role = coerce_role(actor_role)
        if role is not required_role:
            raise TransitionForbidden(
                f"transition {origin.value} -> {destination.value} requires {required_role.value}",
                required_role=required_role.value,
                actor_role=role.value,
            )
    if key in REASON_REQUIRED and not (reason or "").strip():
        raise ReasonRequired(
            f"transition {origin.value} -> {destination.value} requires a reason",
            source=origin.value,
            target=destination.value,
        )
    return Transition(
        source=origin,
        target=destination,
        status=destination,
        token_version_delta=1 if key in TOKEN_REVOKING else 0,
        audit_action=LEGAL_TRANSITIONS[key],
    )
