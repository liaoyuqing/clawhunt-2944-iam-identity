"""Shared fixtures. Database tests need DATABASE_URL pointing at PostgreSQL 16."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.crypto import EnvKeyProvider, MobileCipher  # noqa: E402

TEST_MOBILE_KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
TEST_HASH_KEY = "test-only-mobile-hmac-key"


@pytest.fixture(scope="session", autouse=True)
def crypto_env() -> None:
    os.environ.setdefault("IAM_MOBILE_KEY", TEST_MOBILE_KEY)
    os.environ.setdefault("IAM_MOBILE_HASH_KEY", TEST_HASH_KEY)
    os.environ.setdefault("IAM_MOBILE_KEY_VERSION", "1")


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL is not set")
    return url


@pytest.fixture(scope="session")
def engine(database_url: str):
    eng = create_engine(database_url, pool_pre_ping=True, future=True)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def migrated(engine, database_url: str):
    from alembic import command
    from alembic.config import Config

    os.environ["DATABASE_URL"] = database_url
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture
def session(engine, migrated):
    connection = engine.connect()
    outer = connection.begin()
    db_session = Session(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield db_session
    finally:
        db_session.close()
        if outer.is_active:
            outer.rollback()
        connection.close()


@pytest.fixture(scope="session")
def cipher() -> MobileCipher:
    return MobileCipher(EnvKeyProvider(TEST_MOBILE_KEY, 1), TEST_HASH_KEY.encode("utf-8"))


@pytest.fixture
def org_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def make_user(session, cipher, org_id):
    from app.enums import UserStatus
    from app.services import provision_user

    def factory(*, login_name: str | None = None, mobile: str | None = None,
                status: UserStatus = UserStatus.INVITED, display_name: str = "员工"):
        suffix = uuid.uuid4().hex[:8]
        return provision_user(
            session,
            org_id=org_id,
            login_name=login_name or f"user_{suffix}",
            display_name=display_name,
            mobile=mobile or f"139{uuid.uuid4().int % 100_000_000:08d}",
            cipher=cipher,
            status=status,
        )

    return factory
