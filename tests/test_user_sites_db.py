"""AC3: an employee can never hold two active primary sites."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.errors import PrimarySiteConflict
from app.models import UserSite
from app.services import assign_primary_site, leave_site

pytestmark = pytest.mark.db


def test_first_primary_site_is_accepted(session, make_user, org_id) -> None:
    user = make_user()
    site_id = uuid.uuid4()
    row = assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=site_id)
    session.flush()
    assert row.is_primary is True
    assert row.site_id == site_id
    assert row.left_at is None
    assert session.get(type(user), user.id).site_id == site_id


def test_second_primary_site_is_rejected_by_service(session, make_user, org_id) -> None:
    user = make_user()
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    with pytest.raises(PrimarySiteConflict) as caught:
        assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    assert caught.value.code == "user_site.primary_conflict"


def test_second_primary_site_is_rejected_by_database(session, make_user, org_id) -> None:
    user = make_user()
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    with pytest.raises(IntegrityError) as caught:
        with session.begin_nested():
            session.add(
                UserSite(
                    user_id=user.id,
                    org_id=org_id,
                    site_id=uuid.uuid4(),
                    is_primary=True,
                )
            )
            session.flush()
    assert "uq_user_sites_primary_active" in str(caught.value)


def test_secondary_membership_is_allowed(session, make_user, org_id) -> None:
    user = make_user()
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    session.add(UserSite(user_id=user.id, org_id=org_id, site_id=uuid.uuid4(), is_primary=False))
    session.flush()
    count = session.execute(
        text("SELECT count(*) FROM user_sites WHERE user_id = :uid"), {"uid": user.id}
    ).scalar_one()
    assert count == 2


def test_duplicate_active_membership_is_rejected(session, make_user, org_id) -> None:
    user = make_user()
    site_id = uuid.uuid4()
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=site_id)
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(UserSite(user_id=user.id, org_id=org_id, site_id=site_id, is_primary=False))
            session.flush()


def test_primary_row_must_not_be_closed(session, make_user, org_id) -> None:
    user = make_user()
    with pytest.raises(IntegrityError):
        with session.begin_nested():
            session.add(
                UserSite(
                    user_id=user.id,
                    org_id=org_id,
                    site_id=uuid.uuid4(),
                    is_primary=True,
                    left_at=datetime.now(timezone.utc),
                )
            )
            session.flush()


def test_left_primary_can_be_replaced(session, make_user, org_id) -> None:
    user = make_user()
    first = assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    leave_site(session, user_site_id=first.id)
    assert session.get(type(user), user.id).site_id is None
    second = assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    session.flush()
    assert second.is_primary is True
    assert second.id != first.id
    assert session.get(type(user), user.id).site_id == second.site_id
