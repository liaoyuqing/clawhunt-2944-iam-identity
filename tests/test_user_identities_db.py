"""Third-party identity uniqueness: (provider, corp_id, external_user_id)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.enums import IdentityProvider
from app.errors import IdentityConflict
from app.services import bind_identity

pytestmark = pytest.mark.db


def test_bind_first_identity(session, make_user, org_id) -> None:
    user = make_user()
    row = bind_identity(
        session,
        org_id=org_id,
        user_id=user.id,
        provider=IdentityProvider.WECOM,
        corp_id="corp_alias_01",
        external_user_id="wx_user_001",
    )
    session.flush()
    assert row.provider == "wecom"
    assert row.bound_at is not None


def test_duplicate_identity_is_rejected(session, make_user, org_id) -> None:
    user = make_user()
    bind_identity(
        session, org_id=org_id, user_id=user.id, provider="wecom",
        corp_id="corp_alias_01", external_user_id="wx_user_001",
    )
    with pytest.raises(IdentityConflict) as caught:
        bind_identity(
            session, org_id=org_id, user_id=user.id, provider="wecom",
            corp_id="corp_alias_01", external_user_id="wx_user_001",
        )
    assert caught.value.code == "user_identity.duplicate"
    assert caught.value.detail["constraint"] == "uq_user_identities_external"


def test_same_external_id_on_other_provider_is_allowed(session, make_user, org_id) -> None:
    user = make_user()
    bind_identity(
        session, org_id=org_id, user_id=user.id, provider="wecom",
        corp_id="corp_alias_01", external_user_id="shared_ext_001",
    )
    bind_identity(
        session, org_id=org_id, user_id=user.id, provider="feishu",
        corp_id="corp_alias_01", external_user_id="shared_ext_001",
    )
    session.flush()
    count = session.execute(
        text("SELECT count(*) FROM user_identities WHERE user_id = :uid"), {"uid": user.id}
    ).scalar_one()
    assert count == 2


def test_unknown_provider_is_rejected() -> None:
    with pytest.raises(ValueError):
        IdentityProvider("dingtalk")


def test_provider_check_constraint(session, make_user, org_id) -> None:
    user = make_user()
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO user_identities (org_id, user_id, provider, corp_id, external_user_id)"
                    " VALUES (:org, :uid, 'dingtalk', 'c', 'e')"
                ),
                {"org": org_id, "uid": user.id},
            )


def test_two_users_cannot_share_the_same_identity(session, make_user, org_id) -> None:
    first = make_user()
    second = make_user()
    bind_identity(
        session, org_id=org_id, user_id=first.id, provider="wecom",
        corp_id="corp_alias_01", external_user_id="wx_user_777",
    )
    with pytest.raises(IdentityConflict):
        bind_identity(
            session, org_id=org_id, user_id=second.id, provider="wecom",
            corp_id="corp_alias_01", external_user_id="wx_user_777",
        )
