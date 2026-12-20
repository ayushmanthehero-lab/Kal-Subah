#!/usr/bin/env python3
"""Run the complete app on loopback, with a private local SQLite database."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _try_bind(port: int) -> int | None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        try:
            sock.bind(("127.0.0.1", port))
            return int(sock.getsockname()[1])
        except OSError:
            return None


def _pick_port(requested: int | None) -> int:
    if requested is not None:
        if _try_bind(requested) is None:
            raise SystemExit(
                f"Port {requested} is unavailable or reserved by Windows/another app. "
                f"Try another port, e.g.: python scripts/run_local.py --port 8765 --open-browser"
            )
        return requested
    for candidate in (8000, 8080, 8765, 8888, 5050, 3000, 0):
        bound = _try_bind(candidate)
        if bound is not None:
            if bound != 8000:
                print(f"Note: Port 8000 is reserved or already in use; using port {bound} instead.")
            return bound
    raise SystemExit("Could not bind any local loopback port on 127.0.0.1.")


def import_previous(previous: Path, destination: Path) -> None:
    """One-time local copy. Never replace an existing installation."""
    import sqlite3
    import shutil
    import tempfile
    previous = previous.resolve()
    destination = destination.resolve()
    if (destination / "kal_subah.sqlite3").is_file():
        return
    if destination.exists() or destination.is_relative_to(previous):
        raise SystemExit("Choose a new, empty data location outside the previous installation.")
    db = previous / "kal_subah.sqlite3"
    if not db.is_file():
        raise SystemExit("The previous database was not found. Use START_HERE.md for a fresh install.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        copy = Path(staging) / "new"
        copy.mkdir()
        src = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        dst = sqlite3.connect(copy / "kal_subah.sqlite3")
        try:
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise SystemExit("Database copy failed verification")
        finally:
            dst.close()
            src.close()
        if (previous / "evidence").is_dir():
            shutil.copytree(previous / "evidence", copy / "evidence")
        copy.rename(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=None, help="Port to bind (default: 8000 with automatic fallback)")
    parser.add_argument("--reload", action="store_true", help="Development-only file reload")
    parser.add_argument("--open-browser", action="store_true", help="Open this computer's browser after the app is ready")
    parser.add_argument("--settings-file", type=Path)
    parser.add_argument("--import-existing", type=Path)
    args = parser.parse_args()
    if args.port is not None and not 1024 <= args.port <= 65535:
        parser.error("Choose a port from 1024 through 65535")
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or os.environ.get("APP_ENV") == "aws":
        parser.error("This loopback runner is for local development, not an AWS Lambda runtime")
    os.chdir(ROOT)
    _load_dotenv(args.settings_file or ROOT / ".env")
    if os.getenv("APP_ENV", "local") != "local" or os.getenv("STORE_BACKEND", "sqlite") != "sqlite" or os.getenv("VERCEL"):
        parser.error("Use APP_ENV=local and STORE_BACKEND=sqlite with this local launcher.")
    port = _pick_port(args.port)
    os.environ.setdefault("APP_ENV", "local")
    os.environ.setdefault("STORE_BACKEND", "sqlite")
    os.environ.setdefault("DATA_DIR", str(ROOT / ".data"))
    if args.import_existing:
        import_previous(args.import_existing, Path(os.environ["DATA_DIR"]))
    os.environ.setdefault("CORS_ORIGINS", f"http://localhost:{port},http://127.0.0.1:{port}")
    os.environ["KAL_SUBAH_LOCAL_MONITOR"]="0" if args.reload else "1"
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        import uvicorn
    except ImportError as exc:
        raise SystemExit("Install dependencies first: python -m pip install -r backend/requirements.txt") from exc
    print(f"Kal Subah: http://127.0.0.1:{port}")
    print("Historical replay is available immediately. Live sources start unverified.")
    print("Local reviewer access is for this computer only; do not expose this port publicly.")
    if args.open_browser:
        import threading
        import time
        import urllib.request
        import webbrowser
        def open_when_ready():
            url = f"http://127.0.0.1:{port}"
            for _ in range(50):
                try:
                    with urllib.request.urlopen(url + "/api/health", timeout=1) as response:
                        if response.status == 200:
                            webbrowser.open(url)
                            return
                except Exception:
                    time.sleep(.2)
        threading.Thread(target=open_when_ready, daemon=True).start()
    if not args.reload:
        import threading
        from kal_subah.worker import local_runner
        from kal_subah.service import get_service
        threading.Thread(target=local_runner, args=(get_service(),), daemon=True).start()
    uvicorn.run("kal_subah.api:app", host="127.0.0.1", port=port, reload=args.reload,
                reload_dirs=[str(ROOT / "backend")] if args.reload else None)


if __name__ == "__main__":
    main()
