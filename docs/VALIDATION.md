> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Validation — version 1.1

This is the current release report. The previous version's report and screenshots are archived under `VALIDATION_1.0.md` and `screenshots/v1.0/`; they are not evidence that the updated interface has passed a new browser run.

## Observed results

| Check | Result for this release |
| --- | --- |
| Complete backend suite | **257 tests passed**, with **182 passing subtest outcomes** reported separately; 3 upstream deprecation warnings. |
| Frontend/API integration | **9 checks passed**, **32 real local HTTP requests**, no HTTP failures and no runtime errors, using DOM emulation. |
| JavaScript syntax | All **14 frontend JavaScript files** passed `node --check`. |
| AWS infrastructure template | `cfn-lint --template infra/template.yaml --regions ap-south-1` exited 0. |
| Current real-browser run | **Blocked before any browser checks**: Chromium's executable was missing. The official Playwright browser download returned HTTP 403. |
| Actual source fetches | Both configured public-source discovery attempts failed DNS resolution in this environment. **No successful live crawl or current school instructions are claimed.** |
| AWS launch preflight | Exited 2 because AWS CLI and SAM CLI were absent. Account identity and stack existence were not checked. |
| SAM build of this release | Not executed in this environment. Earlier 1.0 packaging results do not certify the modified 1.1 artifact. |
| AWS deployment / cloud acceptance | Not performed. No live Cognito, DynamoDB, SQS, S3, Bedrock, Textract or SES result is represented as verified. |

The three warning categories were the `anyio` pytest integration's deprecated CallSpec2 name, Starlette's existing `httpx` TestClient integration, and Mangum's event-loop lookup in one local adapter test. They did not fail application assertions. This report does not describe the run as warning-free.

## What the backend checks cover

The suite exercises school, class, activity, weekday and date scope; explicit full and partial withdrawals; correction dependencies; no automatic reinstatement; conflicting instructions; exact start times versus minimum/maximum bounds; pending, stale, failed and changed sources; preserved originals and page-specific evidence; optimistic version checks; local and Cognito authorization; storage transactions; and update fingerprints.

New release cases include:

- Term timetables, term expiry, explicit teaching weekdays, dated holidays and the return to ordinary timings after an exception expires.
- A general reopening that does not invent a special weekend class.
- A remote-to-physical change that does not borrow the online class's start time.
- Compatible time bounds keeping the strictest minimum and maximum.
- Corrected weekday, notice-type and partial-rule interpretations forcing dependent withdrawals back to review.
- Guided preview versus publication, exact evidence checks, strict boolean original-check confirmations, and school/class isolation.
- Private original uploads, preserved bytes, size/type limits, distinct upload provenance and no forged website freshness.
- School-scoped submitter/publisher permissions, revoked grants, forbidden cross-school access and queued permission rechecks.
- Issuer immutability after original collection and source-configuration changes during upload or approval.
- MAMS pagination consistency, changed listings, bounded discovery, Delhi public-index dates and supported document-wrapper handling.
- Real FastAPI routes and local authentication, including private school routes and the AWS adapter path.

Security tests use real temporary RSA signatures with mocked JWKS retrieval. SQLite transactions execute locally; DynamoDB SDK calls are stubbed. Source tests use controlled HTTP documents rather than live school responses. Notification tests use a fake SES client and send no mail. These are focused automated checks, not a production load test or independent security audit.

## Frontend/API workflow actually executed

The DOM integration runner starts a real FastAPI server and temporary SQLite database, imports the real frontend modules and HTML into jsdom, and uses the application controls. Its report is [verification/dom-smoke-report.json](verification/dom-smoke-report.json).

It verified Tomorrow as the initial IST school date; adding two child profiles; uploading a synthetic original; opening its guided review; previewing without publishing; invalidating the preview after an edit; publishing a checked instruction; blocking confirmation before source-coverage acknowledgement; and then showing Class 4 physical attendance at 09:30 while Class 9 remained unknown. The last result was checked in both the API and rendered DOM.

Only a clearly synthetic school/source in an isolated temporary database was changed. Every pre-existing real-source record was compared unchanged. Coverage timestamps were simulated and are explicitly labelled as such. No school website was fetched by this test.

**This was DOM emulation, not a rendered-browser test.** It verifies JavaScript, events, forms, state transitions and API integration. It does not verify CSS, visual layout, mobile overflow, native dialog focus, browser accessibility, cloud login or real source data. The runner polyfills dialog open/close and scrolling. It used Node v24.24.0 and jsdom 31.3.0 as optional QA tools; the app itself has no Node runtime requirement.

## Blocked checks and their evidence

The attempted current browser run is recorded in [screenshots/launch/launch-smoke-report.json](screenshots/launch/launch-smoke-report.json): `passed: false`, `check_count: 0`, and no screenshots. The system Chromium wrapper pointed to a missing executable. The normal Playwright browser installation also failed at its official download endpoint. A cloud-browser attempt could not reach the local server and returned a platform bearer-token error. No access restriction was bypassed and no old screenshot is labelled as a new result.

The actual discovery failure is recorded in [verification/live-source-attempt.json](verification/live-source-attempt.json). The AWS preflight output is in [verification/aws-preflight.txt](verification/aws-preflight.txt). A failed runtime fetch does not prove that the public websites are unavailable elsewhere; it means their connection to this app has not been validated here.

## Reproduce

Backend and infrastructure checks, from the project root:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
cfn-lint --template infra/template.yaml --regions ap-south-1
```

For optional DOM integration, with Node 24 available:

```bash
npm install --prefix /tmp/kal-subah-dom-tools --no-audit --no-fund jsdom@31.3.0
python scripts/smoke_dom.py --node-modules /tmp/kal-subah-dom-tools/node_modules --output /tmp/kal-subah-dom-report.json
```

The temporary dependency path above is a Linux example. Use an equivalent explicit directory on Windows. The script starts its own isolated backend; a separately running server is unnecessary.

For real browser verification when Chromium is available:

```bash
python -m playwright install chromium
python scripts/smoke_launch.py
python scripts/smoke_browser.py
```

Each browser script starts its own temporary backend/database. An installed binary can be selected with `--browser /path/to/chromium`. `smoke_launch.py` covers the new guided reviewer and optional school submission workflows; the older script retains the broader parent/replay journey. They must actually pass before claiming current visual verification.

Actual public-source discovery, without writing a database or approving anything:

```bash
python scripts/check_live_sources.py --source mams-circulars --source delhi-doe --json
```

## Required checks before public use

Follow [LAUNCH_ON_AWS.md](LAUNCH_ON_AWS.md) in the real AWS account. Verify deployment and ordinary/reviewer logins; run actual source collection; establish a reviewed term/calendar baseline; check real class-specific outcomes and source failures; and test enabled notifications. OCR and optional model/email services need their own account-level acceptance. A healthy endpoint is not proof of dependable school coverage.

Parent usability testing and an actual school-data pilot have not occurred. The release has useful running code and reproducible checks, but is not a claim that every school communication channel or every operational risk has been solved.
