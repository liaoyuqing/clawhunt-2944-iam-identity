"""Thin FastAPI surface used by the admin console and by verification runs."""

from __future__ import annotations

import uuid
from typing import Iterator

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import build_engine, build_session_factory
from app.errors import DomainError
from app.models import User, UserSite
from app.services import transition_user


class TransitionRequest(BaseModel):
    target: str = Field(..., description="invited | active | locked | disabled")
    reason: str | None = Field(default=None, max_length=500)


class TransitionResponse(BaseModel):
    user_id: str
    status: str
    token_version: int
    audit_action: str


def get_session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    session = factory()
    try:
        yield session
    finally:
        session.close()


def create_app(database_url: str | None = None) -> FastAPI:
    engine = build_engine(database_url)
    factory = build_session_factory(engine)
    app = FastAPI(title="member-space-iam", version="1.0.0")
    app.state.engine = engine
    app.state.session_factory = factory

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "component": "iam-identity"}

    @app.post("/v1/users/{user_id}/transitions", response_model=TransitionResponse)
    def change_status(
        user_id: uuid.UUID,
        payload: TransitionRequest,
        session: Session = Depends(get_session),
        x_actor_role: str = Header(default="self"),
    ) -> TransitionResponse:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail={"code": "user.not_found"})
        try:
            outcome = transition_user(
                session, user, payload.target, actor_role=x_actor_role, reason=payload.reason
            )
            session.commit()
        except DomainError as exc:
            session.rollback()
            raise HTTPException(status_code=exc.http_status, detail=exc.as_dict()) from exc
        return TransitionResponse(
            user_id=str(user.id),
            status=user.status,
            token_version=user.token_version,
            audit_action=outcome.audit_action,
        )

    @app.get("/v1/users/{user_id}/sites")
    def list_sites(
        user_id: uuid.UUID,
        session: Session = Depends(get_session),
    ) -> dict[str, object]:
        rows = session.execute(select(UserSite).where(UserSite.user_id == user_id)).scalars().all()
        return {
            "user_id": str(user_id),
            "sites": [
                {
                    "site_id": str(row.site_id),
                    "is_primary": row.is_primary,
                    "left_at": row.left_at.isoformat() if row.left_at else None,
                }
                for row in rows
            ],
        }

    return app
