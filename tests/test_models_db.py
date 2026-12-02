"""Database level defaults and constraints for the users table."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.errors import DuplicateAccount

pytestmark = pytest.mark.db


def test_column_defaults(session, make_user) -> None:
    user = make_user()
    session.flush()
    assert user.status == "invited"
    assert user.token_version == 0
    assert user.must_change_password is False
    assert user.totp_enabled is False
    assert isinstance(user.id, uuid.UUID)
    assert user.created_at is not None
    assert user.deleted_at is None


def test_optional_columns_accept_null(session, make_user) -> None:
    user = make_user()
    session.flush()
    assert user.email_encrypted is None
    assert user.password_hash is None
    assert user.password_changed_at is None
    assert user.last_login_at is None


def test_login_name_check_constraint(session, org_id, cipher) -> None:
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO users (org_id, login_name, display_name, mobile_encrypted,"
                    " mobile_key_version, mobile_hash) VALUES (:org, 'Bad_Name', 'x', 'c', 1, 'h')"
                ),
                {"org": org_id},
            )


def test_status_check_constraint(session, org_id) -> None:
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO users (org_id, login_name, display_name, mobile_encrypted,"
                    " mobile_key_version, mobile_hash, status)"
                    " VALUES (:org, 'valid_name', 'x', 'c', 1, 'h', 'suspended')"
                ),
                {"org": org_id},
            )


def test_key_version_check_constraint(session, org_id) -> None:
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.execute(
                text(
                    "INSERT INTO users (org_id, login_name, display_name, mobile_encrypted,"
                    " mobile_key_version, mobile_hash) VALUES (:org, 'valid_name2', 'x', 'c', 0, 'h2')"
                ),
                {"org": org_id},
            )


def test_duplicate_login_name_is_rejected(session, make_user) -> None:
    make_user(login_name="dup_login")
    with pytest.raises(DuplicateAccount) as caught:
        make_user(login_name="dup_login")
    assert caught.value.code == "user.duplicate"
    assert caught.value.detail["constraint"] == "uq_users_login_name"


def test_duplicate_mobile_is_rejected(session, make_user) -> None:
    make_user(mobile="13700001111")
    with pytest.raises(DuplicateAccount) as caught:
        make_user(mobile="13700001111")
    assert caught.value.detail["constraint"] == "uq_users_org_mobile_hash"


def test_mobile_hash_uniqueness_is_scoped_to_org(session, cipher) -> None:
    from app.services import provision_user

    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    provision_user(
        session, org_id=org_a, login_name="mobile_dup_a", display_name="A",
        mobile="13600009999", cipher=cipher,
    )
    with pytest.raises(DuplicateAccount) as caught:
        with session.begin_nested():
            provision_user(
                session, org_id=org_a, login_name="mobile_dup_b", display_name="B",
                mobile="13600009999", cipher=cipher,
            )
    assert caught.value.detail["constraint"] == "uq_users_org_mobile_hash"
    other = provision_user(
        session, org_id=org_b, login_name="mobile_dup_c", display_name="C",
        mobile="13600009999", cipher=cipher,
    )
    session.flush()
    assert other.org_id == org_b


def test_updated_at_is_refreshed_by_database_trigger(session, make_user) -> None:
    user = make_user()
    session.flush()
    uid = user.id
    session.execute(text("UPDATE users SET display_name = 'first' WHERE id = :uid"), {"uid": uid})
    first = session.execute(
        text("SELECT updated_at FROM users WHERE id = :uid"), {"uid": uid}
    ).scalar_one()
    session.execute(text("UPDATE users SET display_name = 'second' WHERE id = :uid"), {"uid": uid})
    second = session.execute(
        text("SELECT updated_at FROM users WHERE id = :uid"), {"uid": uid}
    ).scalar_one()
    assert second > first


def test_group_wide_login_name_uniqueness_spans_orgs(session, cipher) -> None:
    from app.services import provision_user

    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    provision_user(
        session, org_id=org_a, login_name="shared_name", display_name="A",
        mobile="13600002222", cipher=cipher,
    )
    with pytest.raises(DuplicateAccount):
        provision_user(
            session, org_id=org_b, login_name="shared_name", display_name="B",
            mobile="13600003333", cipher=cipher,
        )
