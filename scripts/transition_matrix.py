"""Print the full status matrix; used as AC2 evidence."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.enums import ActorRole, UserStatus  # noqa: E402
from app.errors import DomainError  # noqa: E402
from app.state_machine import resolve_transition  # noqa: E402


def describe(source: UserStatus, target: UserStatus, **kwargs) -> str:
    try:
        outcome = resolve_transition(source, target, **kwargs)
        return f"OK action={outcome.audit_action} delta={outcome.token_version_delta}"
    except DomainError as exc:
        return f"BLOCK {exc.code}"


def main() -> int:
    print("status pair matrix (actor=system_admin, reason=given)")
    print("-----------------------------------------------")
    for source in UserStatus:
        for target in UserStatus:
            detail = describe(source, target, actor_role=ActorRole.SYSTEM_ADMIN, reason="matrix run")
            print(f"{source.value:9s} -> {target.value:9s} {detail}")

    print()
    print("disabled -> active role gate (reason=given)")
    print("------------------------------------------")
    for role in ActorRole:
        detail = describe(UserStatus.DISABLED, UserStatus.ACTIVE, actor_role=role, reason="given")
        print(f"role={role.value:13s} {detail}")

    print()
    print("disabled -> active reason gate (actor=system_admin)")
    print("-------------------------------------------------")
    for label, reason in (("missing", None), ("blank", "   "), ("given", "appeal accepted")):
        detail = describe(
            UserStatus.DISABLED, UserStatus.ACTIVE, actor_role=ActorRole.SYSTEM_ADMIN, reason=reason
        )
        print(f"reason={label:8s} {detail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
