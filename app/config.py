"""Settings loader: every secret is read from the environment, never from files."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping


class ConfigError(RuntimeError):
    """Raised when a mandatory environment variable is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    mobile_key: str
    mobile_key_version: int
    mobile_hash_key: str


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    source = os.environ if env is None else env
    required = ("DATABASE_URL", "IAM_MOBILE_KEY", "IAM_MOBILE_HASH_KEY")
    missing = [name for name in required if not source.get(name)]
    if missing:
        raise ConfigError("missing environment variable(s): " + ", ".join(missing))
    raw_version = source.get("IAM_MOBILE_KEY_VERSION", "1")
    try:
        version = int(raw_version)
    except ValueError as exc:
        raise ConfigError("IAM_MOBILE_KEY_VERSION must be an integer") from exc
    if version < 1:
        raise ConfigError("IAM_MOBILE_KEY_VERSION must be >= 1")
    return Settings(
        database_url=source["DATABASE_URL"],
        mobile_key=source["IAM_MOBILE_KEY"],
        mobile_key_version=version,
        mobile_hash_key=source["IAM_MOBILE_HASH_KEY"],
    )
