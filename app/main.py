"""ASGI entry point: python -m uvicorn app.main:app"""

from __future__ import annotations

from app.api import create_app

app = create_app()
