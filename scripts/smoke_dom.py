#!/usr/bin/env python3
"""Run the real frontend and local API through DOM emulation, with no visual checks.

Optional QA tools only; the deployed app does not require Node or jsdom.
Install a compatible Node release and, outside the application checkout, run:
    npm install --prefix /path/to/qa-tools --no-save jsdom@31.3.0
Then:
    python scripts/smoke_dom.py --node-modules /path/to/qa-tools/node_modules

This creates a temporary SQLite database, starts a loopback API and runs a Node
child in the same process tree. Only the synthetic QA source receives simulated
coverage timestamps. No official website is fetched, and nothing is published
to an existing local database, AWS account, or real school source.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
METHOD = "DOM emulation, no visual checks"


def seed_fixture(directory: Path) -> dict:
    """An explicit QA fixture, never a successful check of a real source."""
    sys.path.insert(0, str(ROOT / "backend"))
    from kal_subah.models import School, Source
    from kal_subah.repository import create_store
    from kal_subah.service import Service
    from kal_subah.settings import Settings

    settings = Settings(aws=False, store_backend="sqlite", data_dir=directory,
                        bedrock_model_id="", email_from="", schedules_enabled=False)
    store = create_store(settings)
    try:
        Service(store, settings).seed()
        school = School(id="qa-dom-school", name="QA DOM School — synthetic test only",
                        district="QA synthetic district", state="Delhi",
                        source_ids=["qa-dom-source"])
        now = datetime.now(timezone.utc).isoformat()
        source = Source(id="qa-dom-source", name="Synthetic QA notice source",
                        url="https://qa-dom.invalid/notices", kind="school",
                        school_id=school.id, district=school.district, state=school.state,
                        allowed_hosts=["qa-dom.invalid"], monitor_enabled=False,
                        status="changed", last_success_at=now, last_checked_at=now,
                        coverage_review_required=True,
                        coverage_note="SIMULATED QA coverage in an ephemeral test database. No website was fetched.")
        store.put("SCHOOL", school.id, school.model_dump(mode="json"), 0)
        store.put("SOURCE", source.id, source.model_dump(mode="json"), 0)
    finally:
        store.db.close()
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    tomorrow = today + timedelta(days=1)
    scope_quote = "QA DOM School: this synthetic notice applies only to Class 4 regular classes."
    attendance_quote = f"Class 4 pupils attend physically at the school on {tomorrow} for regular classes."
    time_quote = f"Class 4 regular classes start at 09:30 IST on {tomorrow}."
    original = "\n".join([
        "SYNTHETIC QA DOCUMENT — temporary integration testing only.",
        "Reference QA-DOM-001", f"Issued {today}", scope_quote,
        attendance_quote, time_quote,
        "No instruction for any other class is established by this test document.",
    ])
    return {"school_id": school.id, "source_id": source.id,
            "today": str(today), "tomorrow": str(tomorrow),
            "scope_quote": scope_quote, "attendance_quote": attendance_quote,
            "time_quote": time_quote, "original_text": original,
            "coverage_simulated": True, "external_source_fetches": 0}


def wait_for_server(process: subprocess.Popen, base: str, log: Path) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("The isolated API exited before startup:\n" + log.read_text()[-4000:])
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(.15)
    raise RuntimeError("The isolated loopback API did not become ready within 30 seconds")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--node", default="node", help="Node executable; jsdom 31.3.0 needs a compatible Node 22/24/26 release")
    parser.add_argument("--node-modules", type=Path, help="External QA tools node_modules directory containing jsdom")
    parser.add_argument("--output", type=Path, help="Optionally save the JSON report to this path")
    args = parser.parse_args()
    node = shutil.which(args.node)
    if not node:
        parser.error("Node was not found. The app itself does not need Node; this optional DOM check does.")
    if args.node_modules and not (args.node_modules / "jsdom" / "package.json").is_file():
        parser.error("--node-modules must contain jsdom/package.json")

    report = {"method": METHOD, "status": "failed", "checks": []}
    with tempfile.TemporaryDirectory(prefix="kal-subah-dom-qa-") as temporary:
        directory = Path(temporary)
        process = None
        log_path = directory / "api.log"
        try:
            fixture_path = directory / "fixture.json"
            fixture_path.write_text(json.dumps(seed_fixture(directory)), encoding="utf-8")
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            base = f"http://127.0.0.1:{port}"
            env = dict(os.environ)
            env.update(APP_ENV="local", STORE_BACKEND="sqlite", DATA_DIR=str(directory),
                       BEDROCK_MODEL_ID="", EMAIL_FROM="", SOURCE_SCHEDULES_ENABLED="false",
                       AWS_EC2_METADATA_DISABLED="true", PYTHONUNBUFFERED="1")
            for key in ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV"):
                env.pop(key, None)
            if args.node_modules:
                env["NODE_PATH"] = str(args.node_modules.resolve())
            with log_path.open("w", encoding="utf-8") as log:
                process = subprocess.Popen([sys.executable, str(ROOT / "scripts/run_local.py"),
                                            "--port", str(port)], cwd=ROOT, env=env,
                                           stdout=log, stderr=subprocess.STDOUT)
                wait_for_server(process, base, log_path)
                result = subprocess.run([node, str(ROOT / "scripts/smoke_dom.mjs"),
                                         "--base", base, "--fixture", str(fixture_path)],
                                        cwd=ROOT, env=env, text=True, capture_output=True,
                                        timeout=100)
                try:
                    report = json.loads(result.stdout)
                except json.JSONDecodeError as exc:
                    raise RuntimeError("The DOM runner did not return a JSON report: "
                                       + (result.stderr or result.stdout)[-4000:]) from exc
                if result.returncode != 0:
                    report["status"] = "failed"
                    if result.stderr.strip():
                        report["runner_diagnostics"] = result.stderr[-3000:]
        except Exception as exc:
            report.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        report["isolated_temporary_database"] = True
        report["real_source_data_modified"] = False
        report["aws_deployed_or_tested"] = False
    formatted = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(formatted, encoding="utf-8")
    print(formatted, end="")
    return 0 if report.get("status") == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
