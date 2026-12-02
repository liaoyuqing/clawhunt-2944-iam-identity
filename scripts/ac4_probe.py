"""AC4 probe: write one employee, then read the row back and hunt the plaintext."""

from __future__ import annotations

import hashlib
import hmac
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.crypto import EnvKeyProvider, MobileCipher  # noqa: E402
from app.db import build_engine  # noqa: E402
from app.services import provision_user  # noqa: E402

PLAINTEXT = "13800001234"


def main() -> int:
    settings = load_settings()
    cipher = MobileCipher(
        EnvKeyProvider(settings.mobile_key, settings.mobile_key_version),
        settings.mobile_hash_key.encode("utf-8"),
    )
    engine = build_engine(settings.database_url)
    login = f"ac4_probe_{uuid.uuid4().hex[:8]}"
    with Session(engine, expire_on_commit=False) as writer:
        user = provision_user(
            writer,
            org_id=uuid.uuid4(),
            login_name=login,
            display_name="probe",
            mobile=PLAINTEXT,
            cipher=cipher,
        )
        writer.commit()
        user_id = user.id
    failures: list[str] = []
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT * FROM users WHERE id = :uid"), {"uid": user_id}
            ).mappings().one()
            print(f"row_columns_read: {len(row)}")
            for column, value in row.items():
                if value is None:
                    continue
                if PLAINTEXT in str(value):
                    failures.append(f"plaintext in column {column}")
            row_json = connection.execute(
                text("SELECT row_to_json(u)::text FROM users u WHERE u.id = :uid"),
                {"uid": user_id},
            ).scalar_one()
            print(f"row_json_plaintext_present: {PLAINTEXT in row_json}")
            if PLAINTEXT in row_json:
                failures.append("plaintext present in row_to_json")
            leaking = connection.execute(
                text("SELECT count(*) FROM users WHERE row_to_json(users)::text LIKE :pattern"),
                {"pattern": f"%{PLAINTEXT}%"},
            ).scalar_one()
            print(f"table_rows_containing_plaintext: {leaking}")
            if leaking:
                failures.append("plaintext found by a table wide scan")
            expected = hmac.new(
                settings.mobile_hash_key.encode("utf-8"), PLAINTEXT.encode("utf-8"), hashlib.sha256
            ).hexdigest()
            print(f"mobile_hash_len: {len(row['mobile_hash'])}")
            print(f"mobile_hash_matches_hmac: {row['mobile_hash'] == expected}")
            if row["mobile_hash"] != expected:
                failures.append("mobile_hash is not HMAC-SHA256 of the plaintext")
            print(f"ciphertext_prefix: {row['mobile_encrypted'][:6]}")
            print(f"mobile_key_version: {row['mobile_key_version']}")
            decrypted = cipher.open(row["mobile_encrypted"], row["mobile_key_version"])
            print(f"decrypts_to_plaintext: {decrypted == PLAINTEXT}")
            if decrypted != PLAINTEXT:
                failures.append("ciphertext does not decrypt to the plaintext")
    finally:
        with Session(engine) as cleaner:
            cleaner.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
            cleaner.commit()
        engine.dispose()
    print("RESULT:", "PASS" if not failures else "FAIL " + "; ".join(failures))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
