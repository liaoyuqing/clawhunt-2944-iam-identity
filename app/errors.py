"""Domain errors carry a stable machine code plus an HTTP status."""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    code = "domain.error"
    http_status = 409

    def __init__(self, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.message = message
        self.detail: dict[str, Any] = detail

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        payload.update(self.detail)
        return payload


class LoginNameInvalid(DomainError):
    code = "user.login_name_invalid"
    http_status = 422


class MobileFormatInvalid(DomainError):
    code = "user.mobile_invalid"
    http_status = 422


class StatusUnknown(DomainError):
    code = "user.status_unknown"
    http_status = 422


class DuplicateAccount(DomainError):
    code = "user.duplicate"
    http_status = 409


class InvalidTransition(DomainError):
    code = "user.invalid_transition"
    http_status = 409


class TransitionForbidden(DomainError):
    code = "user.transition_forbidden"
    http_status = 403


class ReasonRequired(DomainError):
    code = "user.reason_required"
    http_status = 422


class PrimarySiteConflict(DomainError):
    code = "user_site.primary_conflict"
    http_status = 409


class PrimarySiteRequired(DomainError):
    code = "user.primary_site_required"
    http_status = 409


class IdentityConflict(DomainError):
    code = "user_identity.duplicate"
    http_status = 409
