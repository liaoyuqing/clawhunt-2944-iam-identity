"""HTTP surface: status transitions and site listing."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import create_app, get_session
from app.enums import UserStatus

pytestmark = pytest.mark.db


@pytest.fixture
def client(session, engine):
    app = create_app(str(engine.url))
    app.dependency_overrides[get_session] = lambda: session
    with TestClient(app) as test_client:
        yield test_client


def test_healthz(client) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_disable_active_user(client, make_user) -> None:
    user = make_user(status=UserStatus.ACTIVE)
    response = client.post(f"/v1/users/{user.id}/transitions", json={"target": "disabled"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "disabled"
    assert body["token_version"] == 1
    assert body["audit_action"] == "user.disable"


def test_illegal_transition_returns_409(client, make_user) -> None:
    user = make_user()
    response = client.post(f"/v1/users/{user.id}/transitions", json={"target": "locked"})
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "user.invalid_transition"


def test_re_enable_without_reason_returns_422(client, make_user) -> None:
    user = make_user(status=UserStatus.DISABLED)
    response = client.post(
        f"/v1/users/{user.id}/transitions",
        json={"target": "active"},
        headers={"X-Actor-Role": "system_admin"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "user.reason_required"


def test_re_enable_requires_primary_site(client, make_user, org_id) -> None:
    user = make_user(status=UserStatus.DISABLED)
    response = client.post(
        f"/v1/users/{user.id}/transitions",
        json={"target": "active", "reason": "appeal accepted"},
        headers={"X-Actor-Role": "system_admin"},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "user.primary_site_required"


def test_re_enable_with_site_and_reason_succeeds(client, make_user, org_id, session) -> None:
    from app.services import assign_primary_site

    user = make_user(status=UserStatus.DISABLED)
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=uuid.uuid4())
    response = client.post(
        f"/v1/users/{user.id}/transitions",
        json={"target": "active", "reason": "appeal accepted"},
        headers={"X-Actor-Role": "system_admin"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "active"
    assert body["token_version"] == 1
    assert body["audit_action"] == "user.reactivate"


def test_unknown_user_returns_404(client) -> None:
    response = client.post(f"/v1/users/{uuid.uuid4()}/transitions", json={"target": "active"})
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "user.not_found"


def test_list_sites(client, make_user, org_id, session) -> None:
    from app.services import assign_primary_site

    user = make_user()
    site_id = uuid.uuid4()
    assign_primary_site(session, user_id=user.id, org_id=org_id, site_id=site_id)
    response = client.get(f"/v1/users/{user.id}/sites")
    assert response.status_code == 200
    body = response.json()
    assert body["sites"][0]["site_id"] == str(site_id)
    assert body["sites"][0]["is_primary"] is True
