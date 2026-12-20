> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Kal Subah browser application

A dependency-free browser application built with native JavaScript ES modules, HTML, CSS and local SVG artwork. No npm install, bundler, external fonts, analytics, CDN scripts or model calls from the browser are required.

The backend serves this directory at / for local use. For AWS, upload these files to the private website bucket behind CloudFront and generate config.js using the [AWS launch guide](../docs/LAUNCH_ON_AWS.md).

## Runtime configuration

config.js declares window.KAL_SUBAH_CONFIG:

| Key | Meaning |
| --- | --- |
| API_BASE | Public API origin, without a final slash. Empty uses the same origin. |
| AUTH_MODE | cognito for the deployed application. Empty uses /api/config. |
| COGNITO_DOMAIN | Full HTTPS Cognito hosted UI origin. |
| CLIENT_ID | Cognito public app client ID; never a client secret. |
| REGION | AWS region of the Cognito pool. |

config.example.js is an example, not a ready deployment. The runtime configuration contains no AWS access keys, bearer tokens or passwords.

The Cognito callback and logout URL are the website origin followed by /. Views use URL fragments, so a separate callback path or server history fallback is unnecessary. OAuth uses authorization code + S256 PKCE, a one-time state value, a ten-minute transaction limit and the scopes openid, email, profile and aws.cognito.signin.user.admin. Access tokens authenticate private APIs. The ID token is only used to display account information. Session credentials live in sessionStorage, not localStorage. API authorization remains authoritative even though the UI reads the reviewers group to show the appropriate tools.

In explicit local runtime only, /api/config provides the development token. The browser uses x-local-admin for local private requests. The token is never committed to config.js. A Cognito-configured frontend does not fall back to local credentials.

School staff access comes from the server's active school grants. Showing the School desk or a role label does not grant permission to submit, inspect or publish a document. An account without a grant sees access-setup guidance instead of another school's records.

## Views

- **Today:** opens with **Tomorrow** selected in India Standard Time. Today and Tomorrow are the main choices; “Another date or an exam?” reveals the custom date and activity controls. Up to six child aliases stay in this browser. Exact start times are distinguished from earliest permitted starts. Initial live coverage is unverified, and an absent notice never becomes “open”.
- **Historical replay:** isolated scenario data, a visible historical warning, fixed replay cutoff, simulated observation timestamps, editable class/date/activity, original quotations and excluded-notice reasons. Replays cannot create notifications or live subscriptions.
- **Sources & freshness:** the monitoring boundary, checked public pages, collection window, timestamps, failures and pending coverage review. A successful document upload or publication is not a successful website check. Public-source coverage does not claim access to private school messages or a school partnership.
- **Updates:** local change history and authenticated school subscriptions. Account subscriptions monitor today and tomorrow in India Standard Time. Email is optional and unavailable locally; deployment, SES and an eligible verified account email are required.
- **Reviewer desk:** the operator collects registered public sources and reviews preserved originals using a guided form. The form asks for dates, affected classes, instructions and exact supporting passages, then previews the interpretation before publication. Authority notices require an explicit selection of affected supported schools. A school source can also provide a verified regular term timetable with explicit teaching days and term dates. Advanced JSON, transcription and extraction tools remain available in disclosures. Source checks, automatic-check controls, coverage acknowledgement, the school registry and the audit trail remain separate tasks.
- **School desk:** an optional workflow reached through Account → “School staff desk”, or `#school`. Authorized staff can submit a registered official URL or upload an authorized PDF/plain-text original, then review it using the same guided form. Submitter and publisher permissions are enforced by the API. The screen distinguishes staff uploads from fetched public notices. See the [School desk guide](../docs/SCHOOL_PORTAL.md).

The live profile polling interval is 60 seconds while Today is visible and the browser tab is active. Network failures are shown prominently; the previous answer is available only as an explicitly labelled previous result. Background processing is polled without blocking the page, with a bounded wait and a refresh path.

Source controls explain when automatic schedules are disabled by runtime configuration. The operator's “Before families use the pilot” section uses the readiness API to show unresolved source coverage; a fresh source alone does not establish every child's answer.

## Data and display safeguards

All data received from APIs or browser storage is added with text nodes / textContent; it is not interpolated into HTML. External evidence links accept HTTP/HTTPS only, do not allow embedded credentials and use noopener noreferrer. The application requires no inline scripts, inline event handlers or inline style attributes, so the deployment can use a same-origin-only script and style content security policy.

Staff-upload identifiers are displayed as provenance, not turned into external website links. Original downloads require the corresponding API authorization. The upload form requires confirmation that the submitter is authorized and that the document contains no pupil personal details.

Local profiles contain only id, alias, school_id and grade. Aliases are never sent to decision or subscription APIs. Browser history contains local aliases so the user can recognise their own update. Both are specific to the browser and can be removed there.

Reviewer editors retain the loaded version while the server can change. Refreshing a list does not silently replace the record under an unsubmitted review. A version mismatch requires loading the newer record. Preview checks a draft without publishing it. Editing after preview invalidates that preview; publication requires a new preview, an explicit original-check confirmation and a review note.

Publication remains subject to the backend's evidence, page, scope, issuer and immutable-record checks. Authority school scope is selected explicitly. Regular timetables require a school source, term dates and teaching weekdays; the interface does not invent a normal schedule when none is supported. Physical attendance restrictions, online classes and cancellation of classes are separate instructions. A valid JSON parse or a successful preview does not establish that a human interpretation is factually correct.

## Syntax check

From the project root, check the JavaScript with Node 20+:

    node --check frontend/app.js
    node --check frontend/auth.js
    node --check frontend/api.js
    node --check frontend/ui.js
    node --check frontend/config.js
    node --check frontend/config.example.js
    node --check frontend/config.local.example.js
    node --check frontend/modules/today.js
    node --check frontend/modules/replay.js
    node --check frontend/modules/sources.js
    node --check frontend/modules/updates.js
    node --check frontend/modules/reviewer.js
    node --check frontend/modules/guided-review.js
    node --check frontend/modules/school.js

All 14 JavaScript files passed a fresh syntax check. Node is only needed for development checks and optional DOM integration testing; the delivered browser application has no Node runtime dependency.

## Current integration verification

The current DOM integration run passed **9 grouped checks, made 32 real local HTTP requests, and recorded 0 runtime errors**. [scripts/smoke_dom.py](../scripts/smoke_dom.py) starts the real FastAPI backend with a temporary SQLite database; [scripts/smoke_dom.mjs](../scripts/smoke_dom.mjs) loads the actual frontend modules through jsdom. The run exercised Tomorrow defaults, two-child onboarding, original text in the guided reviewer, preview without publication, invalidation after editing, publication, the coverage gate, and different Class 4/Class 9 answers.

The school document and source-health timestamps were explicitly synthetic. No official website was fetched and no real local source data was changed. This run **did not test CSS layout, visual appearance, browser accessibility, native dialog focus, Cognito or AWS**. DOM emulation is not browser acceptance.

For a repeat run, install the optional QA dependency outside the application checkout using a jsdom-compatible Node release, then run from the project root:

    npm install --prefix /path/to/qa-tools --no-save jsdom@31.3.0
    python scripts/smoke_dom.py --node-modules /path/to/qa-tools/node_modules

The wrapper accepts `--node /path/to/node` and `--output /path/to/report.json`. Neither jsdom nor Node is a deployed browser dependency.

### Browser acceptance remains outstanding

The current Playwright launch attempt stopped before any browser checks: `/usr/bin/chromium` points to a missing `/usr/lib/chromium/chromium` executable in this environment. The ordinary Playwright browser download also returned HTTP 403. The [current launch report](../docs/screenshots/launch/launch-smoke-report.json) therefore records `passed: false`, zero checks and no screenshots. It is not evidence that the new interface has passed responsive or visual review.

Both [scripts/smoke_browser.py](../scripts/smoke_browser.py) and [scripts/smoke_launch.py](../scripts/smoke_launch.py) start their own local server and temporary database, and clean up afterward. A separately running server is not required. Their write paths use labelled synthetic documents and do not send email or change the normal local database. Run from the project root on a machine with Chromium available:

    python -m pip install -r requirements-dev.txt
    python -m playwright install chromium
    python scripts/smoke_browser.py
    python scripts/smoke_launch.py

An existing Chromium installation can be selected with `--browser /absolute/path/to/chromium`. The normal application does not require Playwright. Cloud login, cloud original downloads, Textract, Bedrock execution, SQS and real email delivery still require the deployed smoke test.

### Archived 1.0 browser evidence

The previous interface had a Chromium run with 11 grouped checks and all 9 replay scenarios at 1440px and 390px. Those screenshots and its [browser smoke report](../docs/screenshots/v1.0/browser-smoke-report.json) are archived under `docs/screenshots/v1.0/`. They document version 1.0 only, including synthetic review data and labelled historical replays. They do not verify the current Tomorrow-first layout, guided review or School desk.

## Manual verification plan

Use a clean browser profile or clear the kal-subah browser-storage keys before the first-use checks. Run write-path tests against an isolated local DATA_DIR, not a deployed or otherwise used registry.

### 1. Initial state and responsive design

1. Start the backend using the root README and open its local URL over HTTP.
2. At 1440px, confirm the sidebar, source boundary and first-use form are visible; Tomorrow is selected without opening advanced choices.
3. At 390px, confirm the page does not scroll horizontally. The scenario/document rails and code editor may scroll within their own boundaries.
4. Confirm no live result is fabricated and Historical replay is clearly separate.
5. Navigate using Tab, Shift+Tab, Enter and Escape. Verify visible focus, labelled controls, native disclosures and dialog dismissal. Reach the optional School desk through Account without changing the parent view's main navigation.
6. Turn on reduced motion and verify all functions remain usable.

### 2. Local family profiles and live checks

1. Add an alias, school and class. Do not enter a full name.
2. Add a second profile with a different class. Check Today and Tomorrow, then open “Another date or an exam?” and change the custom date and activity.
3. Verify requests contain school, class, date and activity only; no alias is transmitted.
4. With the initial unconfigured sources, confirm the result stays unknown / needs confirmation.
5. Reload: profiles remain. Edit one profile and remove the other.
6. Block the API or take the browser offline. A failed refresh must be visible; a previous answer must not be presented as freshly confirmed.
7. Restore access and retry. In the isolated test database, a change to the live answer fingerprint should create one browser update; identical repeated responses should not. Historical replay must remain separate.

### 3. Historical replay

1. Open each scenario. Verify the historical banner persists on desktop and mobile.
2. Check the scenario’s expected result against its documented fixture.
3. Change class, activity and school date; confirm the new request updates the result.
4. The replay cutoff must be read-only. Reset restores the scenario defaults.
5. Open the original quotations and the excluded-notice explanations.
6. Confirm an earliest-start restriction does not show as an exact announced school time.
7. Inspect Updates: running a replay must not create live notifications.

### 4. Reviewer workflow in an isolated local database

1. Open Reviewer desk in local mode and inspect Documents, Sources, Schools and Audit.
2. Register a clearly named synthetic test school; register a bounded test source and link it to that school.
3. Submit an invalid source URL / disallowed host and confirm the server error is displayed.
4. Collect an authorized test original and wait for the background job to finish. Confirm an error preserves entered values and a pending request cannot be submitted twice.
5. Download the preserved original. Confirm the “Open current source” link remains separate.
6. On a scanned document, open the manual transcription section, preserve [Page N] markers, add a note and explicitly confirm comparison with the original.
7. Use the default guided form to enter issue/effective dates, affected classes, regular/exam scope, instructions and exact quotations with page numbers. Keep an earliest permitted start distinct from the school's exact start; keep a physical-only suspension distinct from cancellation of classes.
8. For an authority document, explicitly select affected supported schools. A missing school selection or unsupported quote must produce a useful error.
9. Preview the interpretation. Confirm no approved notice exists yet. Change a field and verify publication is disabled until another preview succeeds.
10. Attempt publication without the original-check confirmation or review note. Then publish a valid reviewed draft and inspect its immutable notice and audit entry. The parent's answer must still respect the separate source-coverage gate and class scope.
11. For a verified school timetable, choose “Regular term timetable”, enter explicit term dates and teaching weekdays, and verify the dated holiday/closure exception overrides it only within the exception's scope. Missing timetable evidence must not produce a normal school day by assumption.
12. In a second session, change the document. Refresh in the first session: a version warning must appear and the editor must not silently adopt the new version. Reopen an interpretation with a reason and confirmation; verify the earlier record is retained and the new candidate is pending. Test exclusion separately.
13. Open “Advanced editor · JSON” only for the advanced path. Malformed JSON must produce an error; successful formatting must not approve anything. Run extraction only when configured, and confirm a missing extraction configuration leaves guided review available.
14. Check a source, inspect checked pages and the discovery window, then acknowledge only the bounded coverage actually reviewed. Saving a source, uploading a document or publishing an interpretation alone must not mark coverage fresh. Enable/pause automatic checks only when schedules are configured; the control must explain when they are disabled.

### 5. Optional School desk

1. In a deployed test account, open School desk while signed out, then with an account that has no school grant. Verify sign-in/access guidance and the absence of another school's documents.
2. Grant a synthetic test school submitter access with an authorization note. Confirm the school selector and queue are limited to that grant. A submitter can submit but cannot publish.
3. Submit a registered official URL, then an authorized synthetic PDF or plain-text file. Verify the file limit, the no-pupil-personal-details confirmation, visible provenance and access-controlled original download. Uploading must not imply that the public source was successfully checked.
4. Give an authorized test publisher the corresponding school grant. Review the uploaded original through the guided preview and confirmation workflow; verify an instruction for one class does not become an answer for another.
5. Attempt a different school's document endpoint and revoke the grant. Subsequent private API requests must be denied even if a previous screen is still open. This check needs separate authenticated accounts; the local reviewer credential alone does not establish staff isolation.

### 6. Updates and authentication

1. Add and remove a local in-app subscription in an isolated database. Verify local email is disabled.
2. Confirm Today and tomorrow are separate subscription baselines.
3. In AWS, test Cognito login, account updates, refresh-token renewal and logout.
4. Use an account without the reviewers group: parent functions may work but reviewer APIs must be forbidden.
5. Test expired and mismatched OAuth state. Neither should create a signed-in session.
6. If email is enabled, use a verified address and check actual SES delivery; do not infer email delivery from an in-app record.

### Limits of local verification

Local checks do not establish that Cognito, IAM, SES, S3/CloudFront, Bedrock, Textract or the deployment’s asynchronous queue configuration work in a particular AWS account. Those require the documented deployed smoke test and real service credentials. No app screen claims they were tested merely because the local interface renders.
