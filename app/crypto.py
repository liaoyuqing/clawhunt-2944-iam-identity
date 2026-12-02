"""Field level protection for the mobile number.

Local stub: a Fernet symmetric key is read from IAM_MOBILE_KEY and the key
version is persisted next to the ciphertext.  Replacing the stub with KMS means
implementing KeyProvider.key_for(version) against a data-key API; nothing else
in this package has to change.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Protocol

from cryptography.fernet import Fernet, InvalidToken

from app.errors import MobileFormatInvalid

_FERNET_KEY = re.compile(r"^[A-Za-z0-9_-]{43}=$")
_MOBILE = re.compile(r"^[0-9]{6,20}$")


class CryptoError(RuntimeError):
    """Raised for key material problems or undecryptable ciphertext."""


class KeyProvider(Protocol):
    """Contract a KMS backed provider must implement."""

    def key_for(self, version: int | None = None) -> tuple[int, bytes]:
        ...


def normalize_mobile(raw: str) -> str:
    candidate = re.sub(r"[\s-]", "", raw or "")
    if not _MOBILE.match(candidate):
        raise MobileFormatInvalid("mobile must contain 6 to 20 digits")
    return candidate


@dataclass(frozen=True)
class SealedValue:
    ciphertext: str
    key_version: int


class EnvKeyProvider:
    """TRANSITIONAL: single data key, loaded from the environment."""

    def __init__(self, raw_key: str, version: int = 1) -> None:
        if not _FERNET_KEY.match(raw_key or ""):
            raise CryptoError("IAM_MOBILE_KEY must be a urlsafe base64 encoded 32 byte key")
        if version < 1:
            raise CryptoError("mobile key version must be >= 1")
        self._key = raw_key.encode("ascii")
        self._version = version

    @property
    def version(self) -> int:
        return self._version

    def key_for(self, version: int | None = None) -> tuple[int, bytes]:
        if version is not None and version != self._version:
            raise CryptoError(f"key version {version} is not available")
        return self._version, self._key


class MobileCipher:
    """Seals a mobile number and derives a searchable HMAC fingerprint."""

    def __init__(self, provider: KeyProvider, hash_key: bytes) -> None:
        if len(hash_key) < 16:
            raise CryptoError("IAM_MOBILE_HASH_KEY must be at least 16 bytes")
        self._provider = provider
        self._hash_key = hash_key

    def seal(self, raw: str) -> SealedValue:
        mobile = normalize_mobile(raw)
        version, key = self._provider.key_for()
        token = Fernet(key).encrypt(mobile.encode("utf-8")).decode("ascii")
        return SealedValue(ciphertext=token, key_version=version)

    def open(self, ciphertext: str, key_version: int) -> str:
        _, key = self._provider.key_for(key_version)
        try:
            return Fernet(key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise CryptoError("ciphertext cannot be decrypted with the requested key version") from exc

    def fingerprint(self, raw: str) -> str:
        mobile = normalize_mobile(raw)
        return hmac.new(self._hash_key, mobile.encode("utf-8"), hashlib.sha256).hexdigest()
