"""Pure status machine: every legal edge, every illegal edge, every guard."""

from __future__ import annotations

import pytest

from app.enums import ActorRole, UserStatus
from app.errors import InvalidTransition, ReasonRequired, StatusUnknown, TransitionForbidden
from app.state_machine import allowed_targets, resolve_transition


@pytest.mark.parametrize(
    ("source", "target", "action", "delta"),
    [
        (UserStatus.INVITED, UserStatus.ACTIVE, "user.activate", 0),
        (UserStatus.ACTIVE, UserStatus.LOCKED, "user.lock", 1),
        (UserStatus.LOCKED, UserStatus.ACTIVE, "user.unlock", 1),
        (UserStatus.ACTIVE, UserStatus.DISABLED, "user.disable", 1),
        (UserStatus.LOCKED, UserStatus.DISABLED, "user.disable", 1),
    ],
)
def test_legal_transitions(source, target, action, delta) -> None:
    outcome = resolve_transition(source, target)
    assert outcome.status is target
    assert outcome.audit_action == action
    assert outcome.token_version_delta == delta


def test_disabled_to_active_requires_system_admin_and_reason() -> None:
    outcome = resolve_transition(
        UserStatus.DISABLED,
        UserStatus.ACTIVE,
        actor_role=ActorRole.SYSTEM_ADMIN,
        reason="appeal accepted",
    )
    assert outcome.status is UserStatus.ACTIVE
    assert outcome.token_version_delta == 1


@pytest.mark.parametrize("role", [ActorRole.ORG_ADMIN, ActorRole.SELF, None])
def test_disabled_to_active_rejects_non_admin(role) -> None:
    with pytest.raises(TransitionForbidden) as caught:
        resolve_transition(UserStatus.DISABLED, UserStatus.ACTIVE, actor_role=role, reason="x")
    assert caught.value.code == "user.transition_forbidden"
    assert caught.value.detail["required_role"] == "system_admin"


@pytest.mark.parametrize("reason", [None, "", "   "])
def test_disabled_to_active_requires_reason(reason) -> None:
    with pytest.raises(ReasonRequired) as caught:
        resolve_transition(
            UserStatus.DISABLED,
            UserStatus.ACTIVE,
            actor_role=ActorRole.SYSTEM_ADMIN,
            reason=reason,
        )
    assert caught.value.code == "user.reason_required"


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (UserStatus.INVITED, UserStatus.LOCKED),
        (UserStatus.INVITED, UserStatus.DISABLED),
        (UserStatus.ACTIVE, UserStatus.INVITED),
        (UserStatus.LOCKED, UserStatus.INVITED),
        (UserStatus.DISABLED, UserStatus.LOCKED),
        (UserStatus.DISABLED, UserStatus.INVITED),
        (UserStatus.ACTIVE, UserStatus.ACTIVE),
        (UserStatus.LOCKED, UserStatus.LOCKED),
        (UserStatus.DISABLED, UserStatus.DISABLED),
        (UserStatus.INVITED, UserStatus.INVITED),
    ],
)
def test_illegal_transitions_are_rejected(source, target) -> None:
    with pytest.raises(InvalidTransition) as caught:
        resolve_transition(source, target)
    assert caught.value.code == "user.invalid_transition"
    assert caught.value.detail == {"source": source.value, "target": target.value}


def test_allowed_targets_match_the_specification() -> None:
    assert allowed_targets(UserStatus.INVITED) == (UserStatus.ACTIVE,)
    assert allowed_targets(UserStatus.ACTIVE) == (UserStatus.LOCKED, UserStatus.DISABLED)
    assert allowed_targets(UserStatus.LOCKED) == (UserStatus.ACTIVE, UserStatus.DISABLED)
    assert allowed_targets(UserStatus.DISABLED) == (UserStatus.ACTIVE,)


def test_unknown_status_is_reported() -> None:
    with pytest.raises(StatusUnknown) as caught:
        resolve_transition("ghost", UserStatus.ACTIVE)
    assert caught.value.code == "user.status_unknown"


def test_string_inputs_are_coerced() -> None:
    outcome = resolve_transition("active", "locked")
    assert outcome.source is UserStatus.ACTIVE
    assert outcome.target is UserStatus.LOCKED


def test_extra_reason_is_kept_out_of_legal_edges() -> None:
    outcome = resolve_transition(UserStatus.ACTIVE, UserStatus.LOCKED, reason="policy breach")
    assert outcome.audit_action == "user.lock"
