"""AC-adjacent: login_name grammar is enforced in one pure function."""

from __future__ import annotations

import pytest

from app.errors import LoginNameInvalid
from app.services import normalize_login_name


@pytest.mark.parametrize(
    "value",
    [
        "abcd",
        "a123",
        "user_0001",
        "group_admin_2026",
        "a" * 32,
        "0_0_0_0",
    ],
)
def test_accepts_valid_login_names(value: str) -> None:
    assert normalize_login_name(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "abc",
        "a" * 33,
        "User_0001",
        "user-0001",
        "user 0001",
        "user.0001",
        "用户账号",
        "",
        "user_0001 ",
    ],
)
def test_rejects_invalid_login_names(value: str) -> None:
    with pytest.raises(LoginNameInvalid) as caught:
        normalize_login_name(value)
    assert caught.value.code == "user.login_name_invalid"


def test_rejects_non_string_input() -> None:
    with pytest.raises(LoginNameInvalid):
        normalize_login_name(None)  # type: ignore[arg-type]
