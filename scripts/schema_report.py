"""Describe the live schema straight from the PostgreSQL catalogs."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.db import build_engine  # noqa: E402


def main() -> int:
    settings = load_settings()
    engine = build_engine(settings.database_url)
    with engine.connect() as connection:
        print("tables")
        print("------")
        for name in connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
            )
        ).scalars():
            print(name)
        print()
        print("indexes")
        print("-------")
        for name, definition in connection.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' ORDER BY indexname")
        ):
            print(f"{name}: {definition}")
        print()
        print("constraints")
        print("-----------")
        for name, definition in connection.execute(
            text(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
                " WHERE connamespace = 'public'::regnamespace ORDER BY conname"
            )
        ):
            print(f"{name}: {definition}")
    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
