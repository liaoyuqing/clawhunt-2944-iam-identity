"""AC4: the plaintext mobile number must never reach the database."""

from __future__ import annotations

import hashlib
import hmac
import re
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services import provision_user

pytestmark = pytest.mark.db

PLAINTEXT = "13812345678"


@pytest.fixture
def stored_user(engine, migrated, cipher):
    org = uuid.uuid4()
    with Session(engine, expire_on_commit=False) as writer:
        user = provision_user(
            writer,
            org_id=org,
            login_name=f"ac4_{uuid.uuid4().hex[:8]}",
            display_name="测试员工",
            mobile=PLAINTEXT,
            cipher=cipher,
        )
        writer.commit()
        user_id = user.id
    try:
        yield user_id
    finally:
        with Session(engine) as cleaner:
            cleaner.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
            cleaner.commit()


def test_only_ciphertext_and_hash_are_stored(engine, stored_user, cipher) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT mobile_encrypted, mobile_hash, mobile_key_version FROM users WHERE id = :uid"),
            {"uid": stored_user},
        ).mappings().one()
    assert row["mobile_encrypted"] != PLAINTEXT
    assert row["mobile_hash"] != PLAINTEXT
    assert cipher.open(row["mobile_encrypted"], row["mobile_key_version"]) == PLAINTEXT
    expected = hmac.new(b"test-only-mobile-hmac-key", PLAINTEXT.encode(), hashlib.sha256).hexdigest()
    assert row["mobile_hash"] == expected


def test_plaintext_absent_from_the_whole_row(engine, stored_user) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT * FROM users WHERE id = :uid"), {"uid": stored_user}
        ).mappings().one()
        for column, value in row.items():
            if value is None:
                continue
            assert PLAINTEXT not in str(value), f"plaintext leaked into column {column}"


def test_plaintext_absent_from_row_json_and_whole_table(engine, stored_user) -> None:
    with engine.connect() as connection:
        row_json = connection.execute(
            text("SELECT row_to_json(u)::text FROM users u WHERE u.id = :uid"),
            {"uid": stored_user},
        ).scalar_one()
        assert PLAINTEXT not in row_json
        leaking_rows = connection.execute(
            text("SELECT count(*) FROM users WHERE row_to_json(users)::text LIKE :pattern"),
            {"pattern": f"%{PLAINTEXT}%"},
        ).scalar_one()
    assert leaking_rows == 0


def test_ciphertext_is_a_fernet_token(engine, stored_user) -> None:
    with engine.connect() as connection:
        token = connection.execute(
            text("SELECT mobile_encrypted FROM users WHERE id = :uid"), {"uid": stored_user}
        ).scalar_one()
    assert token.startswith("gAAAAA")
    assert len(token) > 60


def test_hash_shape_and_key_version(engine, stored_user) -> None:
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT mobile_hash, mobile_key_version FROM users WHERE id = :uid"),
            {"uid": stored_user},
        ).mappings().one()
    assert re.fullmatch(r"[0-9a-f]{64}", row["mobile_hash"])
    assert row["mobile_key_version"] >= 1
