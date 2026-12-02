"""Fernet stub and HMAC fingerprint, no database required."""

from __future__ import annotations

import hashlib
import hmac

import pytest

from app.crypto import CryptoError, EnvKeyProvider, MobileCipher, normalize_mobile
from app.errors import MobileFormatInvalid

KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="
HASH_KEY = b"unit-test-hash-key"


@pytest.fixture()
def cipher() -> MobileCipher:
    return MobileCipher(EnvKeyProvider(KEY, 3), HASH_KEY)


def test_seal_produces_fernet_token(cipher: MobileCipher) -> None:
    sealed = cipher.seal("13800001234")
    assert sealed.ciphertext.startswith("gAAAAA")
    assert "13800001234" not in sealed.ciphertext
    assert sealed.key_version == 3


def test_open_roundtrip(cipher: MobileCipher) -> None:
    sealed = cipher.seal("138-0000 1234")
    assert cipher.open(sealed.ciphertext, sealed.key_version) == "13800001234"


def test_open_with_unknown_key_version_fails(cipher: MobileCipher) -> None:
    sealed = cipher.seal("13800001234")
    with pytest.raises(CryptoError):
        cipher.open(sealed.ciphertext, sealed.key_version + 1)


def test_fingerprint_matches_manual_hmac(cipher: MobileCipher) -> None:
    expected = hmac.new(HASH_KEY, b"13800001234", hashlib.sha256).hexdigest()
    assert cipher.fingerprint("13800001234") == expected
    assert len(expected) == 64


def test_fingerprint_is_deterministic_across_instances() -> None:
    first = MobileCipher(EnvKeyProvider(KEY, 1), HASH_KEY).fingerprint("13800001234")
    second = MobileCipher(EnvKeyProvider(KEY, 9), HASH_KEY).fingerprint("138 0000 1234")
    assert first == second


def test_fingerprint_differs_per_number(cipher: MobileCipher) -> None:
    assert cipher.fingerprint("13800001234") != cipher.fingerprint("13800001235")


def test_normalize_strips_separators() -> None:
    assert normalize_mobile(" 138-0000-1234 ") == "13800001234"


@pytest.mark.parametrize("value", ["", "13800", "1380000123a", "abc", "138000012345678901234"])
def test_normalize_rejects_bad_numbers(value: str) -> None:
    with pytest.raises(MobileFormatInvalid) as caught:
        normalize_mobile(value)
    assert caught.value.code == "user.mobile_invalid"


def test_env_provider_rejects_short_key() -> None:
    with pytest.raises(CryptoError):
        EnvKeyProvider("not-a-key", 1)


def test_short_hash_key_is_rejected() -> None:
    with pytest.raises(CryptoError):
        MobileCipher(EnvKeyProvider(KEY, 1), b"short")
