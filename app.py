"""Vercel FastAPI entrypoint for Kal Subah."""
from __future__ import annotations

import sys
import os

if os.getenv("VERCEL_ENV") == "production":
    if os.getenv("STORE_BACKEND") != "dynamodb" or not all(
        os.getenv(k) for k in ("TABLE_NAME", "EVIDENCE_BUCKET", "COGNITO_USER_POOL_ID", "COGNITO_CLIENT_ID")
    ):
        raise RuntimeError("Production requires DynamoDB, S3 and Cognito. See PILOT.md.")

from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from kal_subah.api import app  # noqa: E402, F401
