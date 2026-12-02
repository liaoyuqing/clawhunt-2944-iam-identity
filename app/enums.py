"""Closed vocabularies shared by models, services and the HTTP layer."""

from __future__ import annotations

from enum import StrEnum


class UserStatus(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    LOCKED = "locked"
    DISABLED = "disabled"


class IdentityProvider(StrEnum):
    WECOM = "wecom"
    FEISHU = "feishu"


class ActorRole(StrEnum):
    SYSTEM_ADMIN = "system_admin"
    ORG_ADMIN = "org_admin"
    SELF = "self"
