"""Settings must fail fast when a secret is absent."""

from __future__ import annotations

import pytest

from app.config import ConfigError, load_settings

BASE = {
    "DATABASE_URL": "postgresql+psycopg://user:secret@db:5432/iam",
    "IAM_MOBILE_KEY": "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
    "IAM_MOBILE_HASH_KEY": "hash-key",
}


def test_loads_with_default_version() -> None:
    settings = load_settings(BASE)
    assert settings.mobile_key_version == 1


def test_version_override() -> None:
    settings = load_settings({**BASE, "IAM_MOBILE_KEY_VERSION": "7"})
    assert settings.mobile_key_version == 7


@pytest.mark.parametrize("missing", ["DATABASE_URL", "IAM_MOBILE_KEY", "IAM_MOBILE_HASH_KEY"])
def test_missing_secret_fails_fast(missing: str) -> None:
    env = {key: value for key, value in BASE.items() if key != missing}
    with pytest.raises(ConfigError):
        load_settings(env)


@pytest.mark.parametrize("version", ["zero", "0", "-3"])
def test_bad_key_version_is_rejected(version: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({**BASE, "IAM_MOBILE_KEY_VERSION": version})
