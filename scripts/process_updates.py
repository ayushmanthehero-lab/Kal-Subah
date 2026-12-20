#!/usr/bin/env python3
"""Evaluate local change subscriptions once. Never sends email in local mode."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATA_DIR", str(ROOT / ".data"))

if __name__ == "__main__":
    from kal_subah.notifications import process_changes
    from kal_subah.service import get_service
    print(json.dumps(process_changes(get_service()), indent=2))
