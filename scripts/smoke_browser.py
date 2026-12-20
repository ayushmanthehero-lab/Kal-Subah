#!/usr/bin/env python3
"""Exercise the real local UI in an isolated database; no AWS credentials needed.

Install the optional development tool with:
    python -m pip install playwright
    python -m playwright install chromium
Run:
    python scripts/smoke_browser.py
Or provide an existing Chromium executable:
    python scripts/smoke_browser.py --browser /path/to/chromium

The app has no Playwright or Node dependency. This script starts its own loopback
server, creates explicitly synthetic review data in a temporary directory, and
removes that database afterward. It does not fetch school documents or send email.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", help="Optional existing Chromium executable")
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "screenshots")
    args = parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright, expect
    except ImportError:
        parser.error("Install optional browser QA tools: python -m pip install playwright")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    checks: list[str] = []
    page_errors: list[str] = []
    console_errors: list[str] = []

    def checked(label: str) -> None:
        checks.append(label)
        print("PASS", label, flush=True)

    with tempfile.TemporaryDirectory(prefix="kal-subah-browser-") as temporary:
        data_dir = Path(temporary)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {**os.environ, "DATA_DIR": str(data_dir), "APP_ENV": "local",
               "STORE_BACKEND": "sqlite", "BEDROCK_MODEL_ID": "", "AWS_BEARER_TOKEN_BEDROCK": "", "EMAIL_FROM": ""}
        for key in ("AWS_LAMBDA_FUNCTION_NAME", "AWS_EXECUTION_ENV"):
            env.pop(key, None)
        log = (data_dir / "server.log").open("w+")
        server = subprocess.Popen([sys.executable, str(ROOT / "scripts/run_local.py"),
                                   "--port", str(port)], cwd=ROOT, env=env,
                                  stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(120):
                try:
                    with urllib.request.urlopen(base + "/api/health", timeout=1) as response:
                        assert json.load(response)["status"] == "ok"
                    break
                except Exception:
                    if server.poll() is not None:
                        log.seek(0)
                        raise RuntimeError(log.read())
                    time.sleep(.2)
            else:
                raise RuntimeError("Local server did not become ready within 24 seconds")

            with sync_playwright() as pw:
                launch = {"headless": True, "args": [
                          "--disable-dev-shm-usage", "--use-gl=angle",
                          "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]}
                if args.browser:
                    launch["executable_path"] = str(Path(args.browser).resolve())
                browser = pw.chromium.launch(**launch)
                context = browser.new_context(viewport={"width": 1440, "height": 1100},
                                              locale="en-IN", timezone_id="Asia/Kolkata",
                                              accept_downloads=True)
                # Exercise the same no-inline-script/no-inline-style discipline as
                # the deployed CloudFront policy without mocking application APIs.
                csp = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'"
                def strict_page(route):
                    response = route.fetch()
                    route.fulfill(response=response, headers={**response.headers, "content-security-policy": csp})
                context.route(base + "/", strict_page)
                page = context.new_page()
                page.set_default_timeout(20000)
                page.on("pageerror", lambda error: page_errors.append(str(error)))
                page.on("console", lambda message: console_errors.append(message.text)
                        if message.type == "error" else None)
                compare_bodies: list[dict] = []
                page.on("request", lambda request: compare_bodies.append(request.post_data_json)
                        if request.url.endswith("/api/compare") and request.method == "POST" else None)

                def screenshot(name: str) -> None:
                    dismiss = page.get_by_role("button", name="Dismiss message", exact=True)
                    # A toast can disappear between locating it and clicking it.
                    dismiss.evaluate_all("(buttons) => buttons.forEach(button => button.click())")
                    page.locator("#main-content").focus()
                    page.evaluate("window.scrollTo({top:0,left:0,behavior:'instant'})")
                    page.screenshot(path=str(output / name), full_page=True, animations="disabled")

                def no_overflow() -> None:
                    sizes = page.evaluate("({viewport:innerWidth,scroll:document.documentElement.scrollWidth})")
                    assert sizes["scroll"] <= sizes["viewport"], sizes

                def nav(route: str) -> None:
                    page.evaluate("(route) => { location.hash = route; }", route)
                    expect(page.locator("#view-" + route)).to_be_visible()

                def response_click(locator, suffix: str, method: str = "POST"):
                    with page.expect_response(lambda response:
                            response.url.endswith(suffix) and response.request.method == method) as info:
                        locator.click()
                    response = info.value
                    assert response.ok, (response.status, response.text())
                    return response.json()

                requests=[]
                page.on("request",lambda request: requests.append(request.url))
                page.goto(base, wait_until="networkidle")
                assert not any(fragment in url for url in requests for fragment in
                               ("/api/admin/","/api/staff/","/api/sources","/api/scenarios","/modules/reviewer.js","/modules/replay.js"))
                checked("Parent startup makes no admin, demo, source or staff requests")
                expect(page.locator("#family-heading")).to_be_visible()
                assert page.locator("#main-nav a").all_inner_texts()==["Home","My Children","Updates"]
                expect(page.locator("#staff-nav")).to_be_hidden()
                expect(page.locator("#demo-nav")).to_have_count(0)
                expect(page.get_by_text("Which schools can I check?",exact=True)).to_be_visible()
                no_overflow()
                screenshot("today-desktop.png")
                page.set_viewport_size({"width": 390, "height": 844})
                no_overflow()
                page.locator(".family-message").fill("Class 4 at Missing School")
                response_click(page.locator(".family-compose button"), "/api/family/preview")
                confirm = page.get_by_role("button", name="Save & check notices")
                expect(confirm).to_be_disabled()
                expect(page.get_by_label("Nickname for child 1")).to_have_value("Child 1")
                expect(page.get_by_label("School for child 1")).to_have_value("")
                page.locator(".family-message").fill("Sunshine in class 4 and Sunshine in class 9. Both go to MAMS.")
                response_click(page.locator(".family-compose button"), "/api/family/preview")
                expect(confirm).to_be_disabled()
                expect(page.locator(".family-warning")).to_contain_text("already in use")
                checked("Missing schools and duplicates block saving. An unnamed child gets a private label.")
                page.locator(".family-message").fill("Sunshine in class 4 and Moonbeam in class 9. Both go to MAMS.")
                preview = response_click(page.locator(".family-compose button"), "/api/family/preview")
                assert [row["grade"] for row in preview["children"]] == [4,9]
                expect(page.locator(".family-confirm")).to_have_count(2)
                no_overflow()
                expect(page.get_by_role("link", name="Updates", exact=True)).to_be_in_viewport()
                screenshot("today-mobile.png")
                page.set_viewport_size({"width": 1440, "height": 1100})
                checked("Desktop and 390px onboarding: no overflow, two-child preview, navigation visible")

                schools = page.request.get(base + "/api/schools").json()["schools"]
                school_id = next(s["id"] for s in schools if "synthetic" not in s["name"].lower())
                today = page.locator("#view-today")
                dialog = page.get_by_role("dialog")
                live = response_click(today.get_by_role("button", name="Save & check notices"), "/api/compare")
                expect(page.locator("#today-heading")).to_be_visible()
                expect(today.locator("#children-cards").get_by_text("Sunshine",exact=True)).to_be_visible()
                assert len(live["decisions"]) == 2
                assert all(d["attendance"] == "unknown" and d["status"] != "confirmed"
                           for d in live["decisions"])
                expect(today.locator(".decision-card .result-title")).to_have_count(2)
                screenshot("family-desktop.png")
                today.locator(".ai-input").fill("Do both children have school tomorrow?")
                data = response_click(today.locator(".ai-send-button"), "/api/ask")
                assert data["mode"] == "live" and len(data["decisions"]) == 2
                expect(today.locator(".ai-thread .ks-verdict")).to_have_count(2)
                checked("Family question returns two live verdicts")

                today.get_by_text("Another date or an exam?", exact=True).click()
                response_click(today.get_by_role("button", name="An exam", exact=True), "/api/compare")
                assert compare_bodies[-1]["requests"][0]["activity"] == "exam"
                response_click(today.get_by_role("button", name="Tomorrow", exact=True), "/api/compare")
                assert all(set(request).issubset({"school_id", "grade", "date", "activity", "mode"})
                           for body in compare_bodies for request in body["requests"])
                page.reload(wait_until="networkidle")
                expect(today.locator("#children-cards").get_by_text("Sunshine",exact=True)).to_be_visible()
                expect(today.locator("#children-cards").get_by_text("Moonbeam",exact=True)).to_be_visible()
                checked("Two local aliases persist; real live checks stay unknown; exam/date updates send no aliases")

                children=page.locator("#view-children")
                page.get_by_role("link",name="My Children").click()
                expect(children.get_by_role("button",name="Add a child")).to_be_visible()
                page.set_viewport_size({"width":390,"height":844})
                no_overflow()
                screenshot("children.png")
                page.set_viewport_size({"width":1440,"height":1100})
                children.get_by_role("button", name="Edit Sunshine").click()
                children.locator(".family-manual summary").click()
                children.get_by_label("Child’s nickname or alias").fill("Sunny")
                response_click(children.get_by_role("button", name="Save changes"), "/api/compare")
                page.get_by_role("link",name="My Children").click()
                children.get_by_role("button", name="Remove Moonbeam").click()
                dialog.get_by_role("button", name="Remove profile", exact=True).click()
                expect(children.get_by_role("button",name="Edit Sunny")).to_be_visible()
                expect(children.get_by_role("button",name="Edit Moonbeam")).to_have_count(0)
                response_click(page.locator("#main-nav [data-route=today]"),"/api/compare")
                checked("Local alias editing, removal and native confirmation dialog")

                context.set_offline(True)
                expect(page.locator("#connection-banner")).to_be_visible()
                today.get_by_role("button", name="Check notices", exact=True).click()
                expect(today.get_by_text("Unable to verify this check", exact=True)).to_be_visible()
                expect(today.get_by_text(re.compile("Previous answer ·"))).to_be_visible()
                context.set_offline(False)
                response_click(today.get_by_role("button", name="Retry check"), "/api/compare")
                expect(today.locator("#children-cards").get_by_text("Sunny",exact=True)).to_be_visible()
                checked("Offline refresh fails visibly, labels the previous answer, and recovers")

                for old in ("demo","replay"):
                    page.goto(base+"/#"+old,wait_until="networkidle")
                    expect(page.locator("#main-nav")).to_be_visible()
                    expect(page.locator("#view-today")).to_be_visible()
                    expect(page.locator("#view-replay,#demo-nav,[data-route=replay]")).to_have_count(0)
                    expect(page).to_have_url(base+"/#today")
                checked("Legacy links return to the parent home page")

                nav("sources")
                expect(page.locator("#view-sources .source-card").first).to_be_visible()
                no_overflow()
                screenshot("sources-desktop.png")
                nav("updates")
                updates = page.locator("#view-updates")
                expect(updates.get_by_text("No changes yet.", exact=True)).to_be_visible()
                assert updates.locator("#subscription-email").count()==0
                expect(updates.get_by_role("button", name="Follow these updates")).to_be_visible()
                subscription = response_click(updates.get_by_role("button", name="Follow these updates"), "/api/me/subscriptions")
                expect(updates.locator(".subscription-item")).to_have_count(1)
                updates.get_by_role("tab", name="Your account", exact=True).click()
                expect(updates.get_by_text("No account updates yet.", exact=True)).to_be_visible()
                with page.expect_response(lambda r: "/api/me/subscriptions/" in r.url and r.request.method == "DELETE") as info:
                    updates.get_by_role("button", name=re.compile("^Unfollow ")).click()
                assert info.value.ok
                expect(updates.locator(".subscription-item")).to_have_count(0)
                checked("Subscriptions add/remove; local email disabled")

                expect(page.locator("#auth-button")).to_be_hidden()
                page.goto(base+"/#admin",wait_until="networkidle")
                expect(page.locator("#staff-nav")).to_be_visible()
                expect(page.locator("#main-nav")).to_be_hidden()
                reviewer = page.locator("#view-reviewer")
                expect(reviewer.get_by_text("The review queue is clear.", exact=True)).to_be_visible()
                reviewer.get_by_role("tab", name="Documents", exact=True).focus()
                page.keyboard.press("ArrowRight")
                expect(reviewer.get_by_role("tab", name="Sources", exact=True)).to_be_focused()
                expect(reviewer.get_by_role("tab", name="Sources", exact=True)).to_have_attribute("aria-selected", "true")
                page.keyboard.press("End")
                expect(reviewer.get_by_role("tab", name="Audit trail", exact=True)).to_be_focused()
                page.keyboard.press("Home")
                expect(reviewer.get_by_role("tab", name="Documents", exact=True)).to_be_focused()
                checked("Reviewer tabs support keyboard arrows, Home and End with persistent focus")
                reviewer.get_by_role("tab", name="Schools", exact=True).click()
                reviewer.get_by_role("button", name="Add a school").click()
                qa_school = {"id": "qa-browser-school", "name": "QA School — synthetic browser test",
                             "district": "QA", "state": "QA", "source_ids": [], "timezone": "Asia/Kolkata"}
                reviewer.get_by_label("School configuration JSON").fill(json.dumps(qa_school, indent=2))
                response_click(reviewer.get_by_role("button", name="Save school"), "/api/admin/schools/qa-browser-school", "PUT")
                expect(reviewer.get_by_label("School configuration JSON")).to_have_value(re.compile("qa-browser-school"))
                reviewer.get_by_role("tab", name="Sources", exact=True).click()
                reviewer.get_by_role("button", name="Add a source").click()
                source_editor = reviewer.get_by_label("Source configuration JSON")
                template = json.loads(source_editor.input_value())
                assert template["monitor_enabled"] is False and template["link_pattern"] == ".pdf"
                qa_source = {**template, "id": "qa-browser-source", "name": "QA source — synthetic browser test",
                             "url": "https://school.example.org/notices", "school_id": qa_school["id"],
                             "district": "QA", "state": "QA", "allowed_hosts": ["school.example.org"]}
                source_editor.fill(json.dumps(qa_source, indent=2))
                response_click(reviewer.get_by_role("button", name="Save source"), "/api/admin/sources/qa-browser-source", "PUT")
                expect(reviewer.get_by_role("button", name="Acknowledge checked coverage")).to_be_disabled()
                reviewer.get_by_role("tab", name="Schools", exact=True).click()
                qa_school["source_ids"] = [qa_source["id"]]
                reviewer.get_by_label("School configuration JSON").fill(json.dumps(qa_school, indent=2))
                response_click(reviewer.get_by_role("button", name="Save school"), "/api/admin/schools/qa-browser-school", "PUT")
                nav("children")
                children.get_by_role("button", name="Add a child").click()
                children.locator(".family-manual summary").click()
                assert qa_school["id"] in children.get_by_label("School", exact=True).locator("option").evaluate_all("(nodes) => nodes.map(n => n.value)")
                children.get_by_role("button", name="Cancel", exact=True).click()
                checked("School/source registration, literal filters, scheduled opt-in and refreshed family choices")

                # A preserved synthetic original is seeded only in the temporary QA
                # database so review controls can be exercised without web scraping.
                sys.path.insert(0, str(ROOT / "backend"))
                from kal_subah.repository import SQLiteStore
                store = SQLiteStore(data_dir / "kal_subah.sqlite3")
                original_text = "[Page 1]\nSYNTHETIC BROWSER QA. Classes 4 and 9 attend online for this test only."
                raw = original_text.encode()
                digest = hashlib.sha256(raw).hexdigest()
                evidence_key = "evidence/qa-browser-source/" + digest + ".txt"
                preserved = data_dir / evidence_key
                preserved.parent.mkdir(parents=True, exist_ok=True)
                preserved.write_bytes(raw)
                observed = datetime.now(timezone.utc).isoformat()
                doc = {"id": "qa-browser-document", "source_id": qa_source["id"],
                       "url": "https://school.example.org/qa-notice.txt",
                       "title": "SYNTHETIC browser QA original", "sha256": digest,
                       "evidence_key": evidence_key, "content_type": "text/plain", "page_count": 1,
                       "status": "needs_ocr", "text": "", "text_provenance": "unavailable",
                       "created_at": observed, "observed_at": observed, "candidate": None, "error": None}
                store.put("DOCUMENT", doc["id"], doc, 0)
                nav("reviewer")
                reviewer.get_by_role("tab", name="Documents", exact=True).click()
                response_click(reviewer.get_by_role("button", name="Refresh desk"), "/api/admin/documents", "GET")
                expect(reviewer.get_by_role("button", name="Download collected original")).to_be_visible()
                with page.expect_download() as download:
                    reviewer.get_by_role("button", name="Download collected original").click()
                assert Path(download.value.path()).read_bytes() == raw
                reviewer.get_by_text("Provide a checked manual transcription", exact=True).click()
                reviewer.get_by_label("Checked transcription", exact=True).fill(original_text)
                reviewer.get_by_label("Transcription review note").fill("Compared every word against the synthetic preserved original.")
                reviewer.get_by_label("I checked this transcription against the collected original.").check()
                response_click(reviewer.get_by_role("button", name="Save checked transcription"),
                               "/api/admin/documents/qa-browser-document/transcribe")
                reviewer.get_by_text("Advanced editor · JSON", exact=True).click()
                expect(reviewer.get_by_role("button", name="Draft with Bedrock")).to_be_enabled()
                with page.expect_response(lambda r: r.url.endswith("/extract")) as info:
                    reviewer.get_by_role("button", name="Draft with Bedrock").click()
                assert info.value.status == 400
                expect(reviewer.get_by_text("Bedrock is not configured. Set BEDROCK_MODEL_ID or AWS_BEARER_TOKEN_BEDROCK, or use the manual review editor.", exact=True).first).to_be_visible()
                editor = reviewer.get_by_label("Notice candidate JSON")
                editor.fill("{broken")
                reviewer.get_by_role("button", name="Format JSON").click()
                expect(page.locator(".toast").filter(has_text="JSON error:").last).to_be_visible()
                checked("Preserved original download, checked transcription, malformed JSON and unconfigured AI errors")

                doc = store.get("DOCUMENT", doc["id"])
                store.put("DOCUMENT", doc["id"], doc, doc["version"])
                response_click(reviewer.get_by_role("button", name="Refresh desk"), "/api/admin/documents", "GET")
                expect(reviewer.get_by_role("button", name="Load latest version")).to_be_visible()
                expect(reviewer.locator("button").filter(has_text="Approve reviewed notice")).to_be_disabled()
                reviewer.get_by_role("button", name="Load latest version").click()
                dialog.get_by_role("button", name="Load latest", exact=True).click()
                reviewer.get_by_text("Advanced editor · JSON", exact=True).click()
                evidence = {"source_id": qa_source["id"], "document_id": doc["id"], "url": doc["url"],
                            "quote": "Classes 4 and 9 attend online for this test only.", "page": 1}
                candidate = {"id": "qa-browser-notice", "title": "Synthetic online test instruction",
                             "source_id": qa_source["id"], "document_id": doc["id"], "reference": "QA/001",
                             "issued_at": "2020-01-01T12:00:00+05:30", "observed_at": observed,
                             "effective_from": "2020-01-01", "effective_to": "2099-12-31",
                             "school_ids": [qa_school["id"]], "district": "QA", "state": "QA",
                             "review_status": "pending", "rules": [{"id": "qa-online", "field": "attendance",
                              "value": "remote", "grades": [4, 9], "activities": ["regular"], "evidence": [evidence]}],
                             "relations": [], "evidence": [evidence]}
                editor.fill(json.dumps(candidate, indent=2))
                reviewer.get_by_label("Review note", exact=True).fill("Checked original, evidence, dates and synthetic school scope.")
                reviewer.get_by_label("I checked the collected original, school/class scope, effective dates and evidence quotations.").check()
                screenshot("reviewer-desktop.png")
                response_click(reviewer.get_by_role("button", name="Approve reviewed notice"),
                               "/api/admin/documents/qa-browser-document/approve")
                reviewer.get_by_text("Advanced editor · JSON", exact=True).click()
                expect(reviewer.get_by_text("Reviewed record", exact=True)).to_be_visible()
                assert editor.get_attribute("readonly") is not None
                reviewer.get_by_text("Correct a previous review", exact=True).click()
                reviewer.get_by_label("Reopen interpretation reason").fill("Synthetic test checks correction without an issuer withdrawal.")
                reviewer.get_by_role("button", name="Reopen interpretation", exact=True).click()
                response_click(dialog.get_by_role("button", name="Reopen interpretation", exact=True),
                               "/api/admin/documents/qa-browser-document/reopen")
                reviewer.get_by_text("Advanced editor · JSON", exact=True).click()
                expect(reviewer.get_by_role("button", name="Approve reviewed notice")).to_be_enabled()
                reviewer.get_by_label("Review note", exact=True).fill("Synthetic test completed; exclude this document from future answers.")
                reviewer.get_by_role("button", name="Reject document", exact=True).click()
                response_click(dialog.get_by_role("button", name="Reject document", exact=True),
                               "/api/admin/documents/qa-browser-document/reject")
                reviewer.get_by_text("Advanced editor · JSON", exact=True).click()
                expect(reviewer.get_by_text("Reviewed record", exact=True)).to_be_visible()
                checked("Optimistic-version warning, review approval, audited reopen and rejection through real APIs")

                reviewer.get_by_role("tab", name="Audit trail", exact=True).click()
                expect(reviewer.locator(".audit-event").first).to_be_visible()
                screenshot("reviewer-audit.png")
                page.set_viewport_size({"width": 390, "height": 844})
                for route in ("today","children", "sources", "updates", "reviewer"):
                    nav(route)
                    no_overflow()
                page.set_viewport_size({"width": 1440, "height": 1100})
                assert not page_errors, page_errors
                csp_errors = [message for message in console_errors if "content security policy" in message.lower()]
                assert not csp_errors, csp_errors
                checked("All tested views fit 390px; audit renders; no JavaScript or strict-CSP errors")

                report = {"passed": True, "checks": checks, "check_count": len(checks),
                          "uncaught_js_errors": page_errors,
                          "expected_console_errors": len(console_errors),
                          "screenshots": sorted(p.name for p in output.glob("*.png")),
                          "scope": "Local isolated SQLite UI. Synthetic review data. No AWS service verification."}
                (output / "browser-smoke-report.json").write_text(json.dumps(report, indent=2) + "\n")
                print(json.dumps({"passed": True, "check_count": len(checks),
                                  "output": str(output)}, indent=2), flush=True)

                context.close()
                browser.close()
        finally:
            if "store" in locals():
                store.db.close()
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
            log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
