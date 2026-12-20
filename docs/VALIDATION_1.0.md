# Archived validation report — version 1.0.0

Verified on **14 December 2026**. This report distinguishes local application checks, built AWS artifacts, and the cloud checks that still require your account.

## Results

| Check | Observed result |
| --- | --- |
| Backend test suite | **153 test items passed**, with **95 passing subtest outcomes** reported separately by pytest. |
| Real browser smoke journey | **11 grouped checks passed**, covering all **9 replay scenarios**. |
| Browser sizes | Desktop **1440px** and mobile **390px**; all five app views fit without horizontal page overflow. |
| Browser errors | **Zero uncaught JavaScript errors** and **zero strict content-security-policy violations**. Expected errors were deliberately triggered for negative-path checks. |
| JavaScript syntax | All **12 JavaScript files** passed `node --check`. |
| AWS template | `sam validate --lint` passed. |
| AWS packaging | Fresh native Linux Python **3.12**, **x86_64** SAM build succeeded for all four functions. |
| Packaged handlers | API, queue worker, source scheduler, and notifier imported using only the SAM artifact dependency path with Python `-S`. |
| Native dependency | Packaged `cryptography` successfully generated an RSA key; the IST timezone loaded successfully. |
| Actual AWS deployment | **Not performed.** No cloud resource, model call, OCR request, or email send is represented as verified. |

The final backend test run emitted two upstream deprecation warnings: an `anyio` pytest integration name and Starlette's existing `httpx` TestClient integration. They were warnings, not failed application assertions. This report does not call the run warning-free.

## What the backend checks establish

The suite checks date, class, activity and school scope; strict timestamp validation; authentic versus synthetic fixture boundaries; full and partial withdrawals; same-issuer relationships; cycles; no automatic reinstatement; exact times versus time bounds; conflicting instructions; pending/stale/failed source coverage; source-integrity changes; future-information exclusion; and stable decision fingerprints.

Service tests cover immutable collected evidence, quotation and page checks, unsupported geography, false future issue times, source-health forgery, optimistic review versions, approval/audit atomicity, live/replay clock separation, private endpoints, original downloads, checked transcription, source failures, job status, school registration, and owner-scoped subscriptions.

The independent review led to explicit regressions for:

- An original changing from A to B and later returning to A's exact bytes.
- A reviewer changing the source configuration while a check is running.
- A legitimate replacement retiring changed historical evidence without leaving the decision permanently blocked.
- Repeated A→B→A→B notification transitions.
- A tomorrow baseline surviving midnight for an early-morning correction.
- An approved interpretation being reopened and corrected while earlier records remain intact.
- A full withdrawal continuing to apply after a grade-scope correction.
- Changed publisher identity or changed partial-rule meaning forcing a dependent review.
- A republished document with the same publication identity being refused as a fresh order.

Security tests use real ephemeral RSA signatures and mocked JWKS responses. They reject invalid signatures, issuer/client/token-type mismatches, expired/future-issued tokens and missing reviewer roles. They also check that the local header cannot bypass AWS authentication, and that email comes from verified Cognito attributes. Fetch tests check exact HTTPS host boundaries, DNS pinning, private/reserved/multicast addresses, redirects, oversized or unsupported bodies, and bounded link discovery. These are focused tests, not a penetration-test certification.

Storage tests exercise concurrent conditional writes, all-or-nothing transactions, pagination, and finite limits. DynamoDB SDK calls are stubbed; SQLite concurrency is executed locally. Notification tests use a fake SES client and do not send mail. Email remains at-least-once under a crash after provider acceptance.

## Browser journey

The browser script starts the real local Python backend inside an isolated temporary data directory and removes that directory afterward. It runs against rendered HTML/CSS/JavaScript, not a mocked screenshot. Synthetic review evidence is clearly labelled and never enters the ordinary local live database.

The journey covers:

1. First-use screens, desktop/mobile controls and navigation.
2. Two locally stored aliases, persistence, class/activity/date requests and absence of aliases in API payloads.
3. Profile editing, removal and confirmation dialogs.
4. Offline failure, a labelled previous answer, and recovery.
5. All nine replay outcomes, fixed replay clock, evidence and mobile presentation.
6. No live notification from replay; real local subscription creation/deletion; disabled local email.
7. Keyboard reviewer navigation with arrows, Home and End.
8. School/source registry writes, literal listing filters, monitoring opt-in and refreshed parent choices.
9. Collected-original download, checked transcription, malformed JSON and missing-model errors.
10. Optimistic-version warning, approval, audited reopening and rejection through the actual APIs.
11. Audit refresh and all five views under a strict script/style policy, without uncaught JavaScript errors.

The actual screenshots and machine-readable report are in `docs/screenshots/`. The review screenshots show synthetic QA data. Historical screenshots remain prominently labelled replay. No screenshot is a claim that live Delhi school instructions were verified on the build date.

## Reproduce the checks

From the project root, using the Python environment described in the README:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
sam validate --template-file infra/template.yaml --lint --region ap-south-1
```

For browser testing:

```bash
python -m playwright install chromium
python scripts/smoke_browser.py
```

Or pass an installed Chromium binary:

```bash
python scripts/smoke_browser.py --browser /path/to/chromium
```

In the preparation environment the official Playwright download endpoint was blocked. The executed run used an extracted bundled Chromium binary through the script's `--browser` option. The application itself has no Chromium, Playwright or npm dependency; those are verification tools only.

For Lambda packaging on Windows or macOS, use SAM's Linux container path from the AWS guide. The executed build here was native Linux x86_64 with Python 3.12, SAM CLI **1.175.0**, and the project's pinned direct dependencies, including `tzdata==2026.6`. A Windows Docker build was not executed in this Linux environment.

## Checks still required after deployment

Your account must verify actual Cognito sign-in/refresh/logout, reviewer group authorization through API Gateway, CloudFront/private-S3 hosting, permitted source fetches, SQS retries and dead-letter behavior, Textract access, an optional selected Bedrock model, and optional SES delivery. Follow the concrete acceptance list in `AWS_SETUP.md`.

The project has not undergone a production load test, independent security audit, formal accessibility audit, or parent usability study. Source coverage remains explicitly bounded and human review remains required. These limits are part of the product behavior and documentation, not hidden behind a successful local test count.
