#!/usr/bin/env python3
"""Exercise launch workflows through the real local API and browser UI.

Uses a temporary SQLite database and clearly synthetic schools/documents only.
No public source is fetched, no AWS service is mocked as verified, and no mail
is sent. A browser installation is required:

    python -m playwright install chromium
    python scripts/smoke_launch.py

Use --browser /absolute/path/to/chrome for an existing Chromium installation.
A missing/blocked browser writes a failed report and exits nonzero; it is never
reported as a passed or skipped interaction test.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Optional existing Chromium executable")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "screenshots" / "launch")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    checks: list[str] = []
    screenshots: list[str] = []
    page_errors: list[str] = []
    report = {
        "passed": False,
        "scope": "Real local API and isolated SQLite data. Synthetic source-health records only. No AWS or live website verification.",
        "checks": checks,
        "screenshots": screenshots,
        "uncaught_js_errors": page_errors,
    }

    def checked(label: str) -> None:
        checks.append(label)
        print("PASS", label, flush=True)

    try:
        from playwright.sync_api import sync_playwright, expect
    except ImportError:
        report["blocked"] = "Playwright is not installed. Install requirements-dev.txt and Chromium."
        (output / "launch-smoke-report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(report["blocked"], file=sys.stderr)
        return 2

    try:
        with tempfile.TemporaryDirectory(prefix="kal-subah-launch-") as temporary:
            data_dir = Path(temporary)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            base = f"http://127.0.0.1:{port}"
            env = {**os.environ, "DATA_DIR": str(data_dir), "APP_ENV": "local",
                   "STORE_BACKEND": "sqlite", "BEDROCK_MODEL_ID": "", "AWS_BEARER_TOKEN_BEDROCK": "", "EMAIL_FROM": ""}
            for name in ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV"):
                env.pop(name, None)
            log = (data_dir / "server.log").open("w+")
            server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "run_local.py"),
                                       "--port", str(port)], cwd=ROOT, env=env,
                                      stdout=log, stderr=subprocess.STDOUT)
            store = None
            try:
                for _ in range(120):
                    try:
                        with urllib.request.urlopen(base + "/api/config", timeout=1) as response:
                            config = json.load(response)
                        break
                    except Exception:
                        if server.poll() is not None:
                            log.seek(0)
                            raise RuntimeError(log.read())
                        time.sleep(.2)
                else:
                    raise RuntimeError("Local server did not start within 24 seconds")

                def api(path: str, body=None, method="GET"):
                    request = urllib.request.Request(
                        base + path,
                        data=json.dumps(body).encode() if body is not None else None,
                        headers={"Content-Type": "application/json", "X-Local-Admin": config["local_admin_token"]},
                        method=method,
                    )
                    with urllib.request.urlopen(request, timeout=30) as response:
                        return json.load(response)

                schools = []
                for number in (1, 2):
                    school = {"id": f"qa-launch-school-{number}", "name": f"QA Launch School {number} — synthetic",
                              "district": "QA", "state": "QA", "source_ids": [], "timezone": "Asia/Kolkata"}
                    api("/api/admin/schools/" + school["id"], {"school": school, "expected_version": 0}, "PUT")
                    schools.append(school)
                authority = {"id": "qa-launch-authority", "name": "QA authority — synthetic",
                             "url": "https://authority.example.org/notices", "kind": "authority", "school_id": None,
                             "district": "QA", "state": "QA", "allowed_hosts": ["authority.example.org"], "link_pattern": ".txt"}
                school_source = {"id": "qa-launch-school-source", "name": "QA school source — synthetic",
                                 "url": "https://school.example.org/notices", "kind": "school", "school_id": schools[0]["id"],
                                 "district": "QA", "state": "QA", "allowed_hosts": ["school.example.org"], "link_pattern": ".txt"}
                for source in (authority, school_source):
                    api("/api/admin/sources/" + source["id"], {"source": source, "expected_version": 0}, "PUT")
                current_schools = {s["id"]: s for s in api("/api/schools")["schools"]}
                for index, school in enumerate(schools):
                    school["source_ids"] = [authority["id"], school_source["id"]] if index == 0 else [authority["id"]]
                    api("/api/admin/schools/" + school["id"], {"school": school, "expected_version": current_schools[school["id"]]["version"]}, "PUT")

                sys.path.insert(0, str(ROOT / "backend"))
                from kal_subah.repository import SQLiteStore
                store = SQLiteStore(data_dir / "kal_subah.sqlite3")
                today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
                tomorrow = today + timedelta(days=1)
                now = datetime.now(timezone.utc).isoformat()
                authority_text = "[Page 1]\nSYNTHETIC QA AUTHORITY. Circular QA/A1. Class 4 must not begin before 09:00 on " + tomorrow.isoformat() + "."
                raw = authority_text.encode()
                digest = hashlib.sha256(raw).hexdigest()
                key = "evidence/qa-launch-authority/" + digest + ".txt"
                preserved = data_dir / key
                preserved.parent.mkdir(parents=True, exist_ok=True)
                preserved.write_bytes(raw)
                document = {"id": "qa-launch-authority-document", "source_id": authority["id"],
                            "url": "https://authority.example.org/qa.txt", "title": "Synthetic authority original",
                            "sha256": digest, "evidence_key": key, "content_type": "text/plain", "page_count": 1,
                            "status": "pending", "text": authority_text, "text_provenance": "synthetic_test_fixture",
                            "created_at": now, "observed_at": now, "candidate": None, "error": None}
                store.put("DOCUMENT", document["id"], document, 0)

                def source_health(source_id: str, *, stale: bool = False) -> None:
                    source = store.get("SOURCE", source_id)
                    stamp = (datetime.now(timezone.utc) - timedelta(days=10) if stale else datetime.now(timezone.utc)).isoformat()
                    source.update(status="healthy", last_checked_at=stamp, last_success_at=stamp,
                                  coverage_review_required=False, pending_review=False,
                                  coverage_note="Synthetic source-health fixture in isolated browser QA; no website fetch occurred.")
                    store.put("SOURCE", source_id, source, source["version"])

                with sync_playwright() as pw:
                    launch = {"headless": True, "args": [ "--disable-dev-shm-usage",
                              "--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]}
                    if args.browser:
                        launch["executable_path"] = str(Path(args.browser).resolve())
                    try:
                        browser = pw.chromium.launch(**launch)
                    except Exception as error:
                        report["blocked"] = "Chromium could not start: " + str(error).split("Call log:")[0]
                        raise
                    context = browser.new_context(viewport={"width": 1440, "height": 1100}, locale="en-IN",
                                                  timezone_id="Asia/Kolkata", accept_downloads=True)
                    csp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'"

                    def strict_page(route):
                        response = route.fetch()
                        route.fulfill(response=response, headers={**response.headers, "content-security-policy": csp})

                    context.route(base + "/", strict_page)
                    page = context.new_page()
                    page.on("pageerror", lambda error: page_errors.append(str(error)))

                    def nav(route: str):
                        page.goto(base + "/#" + route, wait_until="networkidle")
                        expect(page.locator("#view-" + route)).to_be_visible()

                    def post_click(control, suffix: str, expected_status=200):
                        with page.expect_response(lambda r: r.url.endswith(suffix) and r.request.method == "POST") as result:
                            control.click()
                        assert result.value.status == expected_status, result.value.text()
                        return result.value.json()

                    def no_overflow():
                        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1"), "Horizontal page overflow"

                    def screenshot(name: str):
                        page.screenshot(path=str(output / name), full_page=False)
                        screenshots.append(name)

                    def metadata(editor, title: str, reference: str, quote: str):
                        editor.get_by_label("Notice title", exact=True).fill(title)
                        editor.get_by_label("Reference / circular number", exact=True).fill(reference)
                        editor.get_by_label("Issue date", exact=True).fill(today.isoformat())
                        editor.get_by_label("Effective from", exact=True).fill(tomorrow.isoformat())
                        editor.get_by_label("Effective through", exact=True).fill(tomorrow.isoformat())
                        editor.get_by_label("Passage identifying this notice and its scope", exact=True).fill(quote)

                    def publish(editor, suffix: str):
                        expect(editor.get_by_role("button", name="Publish reviewed notice", exact=True)).to_be_disabled()
                        editor.get_by_label("Publication review note", exact=True).fill("Compared the synthetic original, dates, scope and supporting passages.")
                        editor.get_by_label("I checked the original document, school and class scope, dates, and exact supporting passages.", exact=True).check()
                        return post_click(editor.get_by_role("button", name="Publish reviewed notice", exact=True), suffix)

                    nav("today")
                    today_view = page.locator("#view-today")
                    today_view.get_by_text("Ask without saving",exact=True).click()
                    expect(today_view.locator(".ai-input")).to_be_visible()
                    no_overflow()
                    screenshot("parent-desktop.png")
                    checked("Tomorrow is the default; date/exam options are progressively disclosed")

                    nav("reviewer")
                    reviewer = page.locator("#view-reviewer")
                    editor = reviewer.locator(".guided-default .guided-editor")
                    expect(editor).to_be_visible()
                    assert not reviewer.locator(".advanced-review").first.evaluate("node => node.open")
                    metadata(editor, "Synthetic authority timing", "QA/A1", "SYNTHETIC QA AUTHORITY. Circular QA/A1.")
                    editor.get_by_label(schools[0]["name"], exact=True).check()
                    expect(editor.get_by_label(schools[1]["name"], exact=True)).not_to_be_checked()
                    rule = editor.locator(".guided-rule").first
                    rule.get_by_label("Instruction 1 type", exact=True).select_option("earliest_start")
                    rule.get_by_label("Time · IST", exact=True).fill("09:00")
                    rule.get_by_label("Class 4", exact=True).check()
                    rule.get_by_label("Exact supporting passage", exact=True).fill("This invented quotation is not in the original.")
                    post_click(editor.get_by_role("button", name="Preview this interpretation", exact=True), "/preview-guided", 400)
                    assert not store.list("NOTICE")
                    rule.get_by_label("Exact supporting passage", exact=True).fill("Class 4 must not begin before 09:00 on " + tomorrow.isoformat() + ".")
                    post_click(editor.get_by_role("button", name="Preview this interpretation", exact=True), "/preview-guided")
                    expect(editor.locator(".guided-summary")).to_be_visible()
                    editor.get_by_label("Notice title", exact=True).fill("Synthetic authority timing checked")
                    expect(editor.get_by_text("The draft changed. Preview it again before publishing.", exact=True)).to_be_visible()
                    expect(editor.get_by_role("button", name="Publish reviewed notice", exact=True)).to_be_hidden()
                    expect(editor.locator("button").filter(has_text="Publish reviewed notice")).to_be_disabled()
                    post_click(editor.get_by_role("button", name="Preview this interpretation", exact=True), "/preview-guided")
                    screenshot("guided-review-desktop.png")
                    result = publish(editor, "/publish-guided")
                    assert result["notice"]["school_ids"] == [schools[0]["id"]]
                    assert result["notice"]["rules"][0]["field"] == "earliest_start"
                    checked("Operator guided authority review requires explicit school scope, rejects missing evidence and invalidates edited previews")

                    nav("school")
                    staff = page.locator("#view-school")
                    staff.get_by_label("School", exact=True).select_option(schools[0]["id"])
                    expect(staff.get_by_text("No school documents to review yet.", exact=True)).to_be_visible()
                    staff.get_by_text("Upload a school document instead", exact=True).click()
                    text = "SYNTHETIC SCHOOL NOTICE. Circular QA/S1. Class 4 attends remotely on " + tomorrow.isoformat() + ". No real school instructions."
                    staff.get_by_label("School document file", exact=True).set_input_files({"name": "QA-school-notice.txt", "mimeType": "text/plain", "buffer": text.encode()})
                    staff.get_by_label("I am authorized to submit this school document, and it contains no pupil personal details.", exact=True).check()
                    upload = post_click(staff.get_by_role("button", name="Upload for review", exact=True), "/api/staff/uploads")
                    expect(staff.locator(".guided-editor")).to_be_visible()
                    editor = staff.locator(".guided-editor")
                    metadata(editor, "Synthetic remote class", "QA/S1", "SYNTHETIC SCHOOL NOTICE. Circular QA/S1.")
                    editor.get_by_label("What are you recording?", exact=True).select_option("routine")
                    expect(editor.get_by_label("Mon", exact=True)).to_be_visible()
                    assert editor.get_by_label("Effective through", exact=True).get_attribute("required") is not None
                    editor.get_by_label("What are you recording?", exact=True).select_option("instruction")
                    expect(editor.get_by_label("Mon", exact=True)).to_have_count(0)
                    rule = editor.locator(".guided-rule").first
                    rule.get_by_label("Instruction", exact=True).select_option("remote")
                    rule.get_by_label("Class 4", exact=True).check()
                    rule.get_by_label("Exact supporting passage", exact=True).fill("Class 4 attends remotely on " + tomorrow.isoformat() + ".")
                    post_click(editor.get_by_role("button", name="Preview this interpretation", exact=True), "/preview")
                    publish(editor, "/publish")
                    expect(staff.get_by_text("Reviewed interpretation", exact=True)).to_be_visible()
                    with page.expect_download() as download:
                        staff.get_by_role("button", name="Download original", exact=True).click()
                    assert Path(download.value.path()).read_bytes() == text.encode()
                    assert upload["document"]["url"].startswith("urn:kal-subah:upload:")
                    checked("School upload preserves exact bytes, labels its origin, exposes timetable controls and publishes only after review")

                    pending = api("/api/decisions", {"school_id": schools[0]["id"], "grade": 4, "date": tomorrow.isoformat()}, "POST")
                    assert pending["status"] != "confirmed" and pending["attendance"] == "unknown"
                    source_health(authority["id"])
                    source_health(school_source["id"])
                    applied = api("/api/decisions", {"school_id": schools[0]["id"], "grade": 4, "date": tomorrow.isoformat()}, "POST")
                    assert applied["status"] == "confirmed" and applied["attendance"] == "remote", applied
                    assert applied["earliest_start"] == "09:00" and applied["start_time"] is None
                    for school_id, grade in [(schools[0]["id"], 9), (schools[1]["id"], 4)]:
                        excluded = api("/api/decisions", {"school_id": school_id, "grade": grade, "date": tomorrow.isoformat()}, "POST")
                        assert excluded["attendance"] == "unknown", excluded
                    checked("Unverified coverage blocks confirmation; synthetic verified coverage applies only to the right school and class")

                    nav("today")
                    today_view = page.locator("#view-today")
                    today_view.get_by_text("Set up my family",exact=True).click()
                    today_view.locator(".family-manual summary").click()
                    today_view.get_by_label("Child’s nickname or alias", exact=True).fill("QA child")
                    today_view.get_by_label("School", exact=True).select_option(schools[0]["id"])
                    today_view.get_by_label("Class", exact=True).select_option("4")
                    post_click(today_view.get_by_role("button", name="Add to my morning", exact=True), "/api/compare")
                    expect(today_view.get_by_role("button", name="Tomorrow", exact=True)).to_have_attribute("aria-pressed", "true")
                    assert not today_view.locator(".parent-options").evaluate("node => node.open")
                    expect(today_view.locator(".decision-card .result-title")).to_have_text(applied["headline"])
                    source_health(school_source["id"], stale=True)
                    stale_result = post_click(today_view.get_by_role("button", name="Check notices", exact=True), "/api/compare")
                    assert stale_result["decisions"][0]["status"] == "stale"
                    assert stale_result["decisions"][0]["attendance"] == "unknown"
                    checked("Parent onboarding uses the real API and an overdue source removes the actionable answer")

                    page.set_viewport_size({"width": 390, "height": 844})
                    for route in ("today", "reviewer", "school", "sources", "updates", "replay"):
                        nav(route)
                        no_overflow()
                    nav("today")
                    screenshot("parent-mobile.png")
                    nav("school")
                    screenshot("school-desk-mobile.png")
                    assert not page_errors, page_errors
                    checked("All six routes fit a 390px viewport without uncaught JavaScript errors")
                    report["passed"] = True
                    context.close()
                    browser.close()
            finally:
                if store is not None:
                    store.db.close()
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
                log.close()
    except Exception as error:
        report["error"] = str(error)
        print("Launch smoke test did not pass:", str(error), file=sys.stderr)
    finally:
        report["check_count"] = len(checks)
        (output / "launch-smoke-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"passed": report["passed"], "check_count": len(checks), "output": str(output)}, indent=2))
    return 0 if report["passed"] else 2 if report.get("blocked") else 1


if __name__ == "__main__":
    raise SystemExit(main())
