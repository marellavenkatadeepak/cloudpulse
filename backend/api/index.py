"""Vercel Python entrypoint for the CloudPulse FastAPI application."""
from __future__ import annotations

import sys
from pathlib import Path

# Vercel executes this file from api/; make the backend package importable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app  # noqa: E402

__all__ = ["app"]
