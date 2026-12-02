"""Engine and session helpers kept free of import-time side effects."""

from __future__ import annotations

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def build_engine(url: str | None = None) -> Engine:
    target = url or os.environ["DATABASE_URL"]
    return create_engine(target, pool_pre_ping=True, future=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)
