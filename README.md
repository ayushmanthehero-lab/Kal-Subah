**Read [SETUP.md](SETUP.md) first for the public link, AWS, Vercel and installation.**

# Kal Subah 1.6.1 | Start here

For the multi-school preview run **Start_Checked_Parents.bat**. Read [PARENT_ASSISTANT.md](PARENT_ASSISTANT.md) for the school list, test prompts, limits and optional paid Ergo launcher. The instructions below describe older builds and other deployment modes.

---


**Start with [PARENT_PILOT.md](PARENT_PILOT.md) for this release.**

> **Public notice pipeline update**  See [START_HERE.md](START_HERE.md) for current batching, archive discovery, restart behavior and safety budgets. Earlier pilot validation reports describe the previous release.

> **Mumbai + Vercel**  Start with [START_HERE.md](START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Kal Subah?

Parents open Home at http://127.0.0.1:8765/ and press Ctrl+F5 once after upgrading. Use the same browser and port to keep saved profiles. Try "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS." Select Fill details, check the school and classes, then Save & check notices. My Children lets you edit profiles. Updates shows changes while the app is open. Only registered schools can be matched.

Never publish this local server. Anyone using it on your computer has local reviewer access.

Staff open http://127.0.0.1:8765/#admin and choose Sources. Select a source, choose Enable automatic checks, then Enable checks. Repeat for each school or authority you want to monitor. The normal local launcher checks enabled sources when due while it is running. Reload mode disables the local schedule. Cloud monitoring requires the AWS schedule. Automatic drafting can incur Bedrock charges. Staff still verify coverage and approve notices before the app confirms attendance. Parents do none of these steps.

**For this child, at this school, on this date: which reviewed instructions still apply?**

Kal Subah is a working web application for school notices that change because of winter closures, fog, reopening orders, online classes, and exam exceptions. It keeps collection, interpretation, review, and the final decision separate. A document is evidence; downloading or summarizing it does not automatically make it a current instruction.

The code, source research, historical examples, synthetic stress cases, AWS infrastructure, and setup instructions are included. The January 2024 replays are not present-day school advice.

## Family setup with Amazon Ergo

Try "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS." You can also try "Classes 4 and 9 at MAMS" without names. Choose Fill details, review the matches and select Save & check notices. You can correct any field. A new browser starts with family setup. Returning users can choose Add a child or Edit.

The preview sends your setup message to the server and, when configured, to Amazon Bedrock. The Mumbai endpoint uses a global inference profile that may process data outside India. Omit real names, addresses, contact details and student IDs. Local matching works for simple examples without a key and is labelled when used. A successful model preview says Amazon Ergo filled these details.

The app matches registered schools only. MAMS means Maharaja Agrasen Model School, Pitampura. If a school is missing or ambiguous, select it or ask an authorized reviewer to register its official source. Unverified attendance stays unknown.

Updates pre-fills the first saved profile. Choose another nickname to switch school and class. Review any existing subscriptions separately after changing a profile. Email still requires consent.

Optional paid automation for reviewers is off by default. Set AUTO_DRAFT_NOTICES=true in .env and restart, or pass AutoDraftNotices=true with the other SAM parameter overrides for AWS. New readable circulars collected from official websites can then go to Bedrock for a draft, including after OCR. This does not schedule collection, backfill old records, or publish notices. Review each draft against the original. Use manual review if a draft fails.

## Version 1.1: practical launch candidate

The visual theme is preserved. Parents land on **Tomorrow**; other dates and exam checks are optional controls. Reviewers use a guided form, with raw JSON available only in the advanced editor.

New in this package:

- Public-source connectors for the MAMS circular archive and Delhi DoE public circular index, including pagination, PDF-wrapper handling and explicit collection boundaries.
- Guided review of original notices, with exact quoted evidence and a preview before publication.
- Verified regular timetables with term dates and teaching weekdays, plus dated holiday/closure/timing exceptions. No default timetable is invented.
- Optional school-scoped submissions, private original uploads, submitter/publisher roles and revocable access. A school partnership is not required for the independent public-source pilot.
- Clear source readiness, an automatic-check toggle when AWS scheduling is enabled, and an AWS launch helper.

**Current release boundary:** no AWS deployment or successful live source crawl is claimed from the build environment. The actual account, source connections and a real browser acceptance check still need verification before inviting families. See [current launch status](docs/LAUNCH_STATUS.md), [current test evidence](docs/VALIDATION.md), and [the AWS launch guide](docs/LAUNCH_ON_AWS.md).

## Start here

| What you want to do | Where to start |
| --- | --- |
| Try the complete application on your computer | Local setup below; no AWS credentials required |
| Deploy into your own AWS account | [Guided launch](docs/LAUNCH_ON_AWS.md); [detailed AWS reference](docs/AWS_SETUP.md) |
| Understand the researched problem and competing products | [Research](docs/RESEARCH.md) |
| Configure actual schools, sources, and reviewers | [Operations](docs/OPERATIONS.md) |
| Understand correctness and security choices | [Architecture and decision rules](docs/ARCHITECTURE.md) |
| See exactly what was tested | [Validation report](docs/VALIDATION.md) |

## Run locally on Windows

Install **Python 3.12** from [python.org](https://www.python.org/downloads/), extract the ZIP, then double-click **Start_Kal_Subah.bat** inside its `kal-subah` folder. It creates a local Python environment, installs the pinned dependencies, starts the app, and opens your browser after the server is ready.

Alternatively, open PowerShell in that folder and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe scripts\run_local.py
```

Open **http://127.0.0.1:8000**. Stop the server with **Ctrl+C**.

No virtual-environment activation, PowerShell execution-policy change, Node.js, Docker, paid API, or AWS login is needed for this local experience. The reviewer session is supplied by the loopback development server. It is not a cloud login. Do not expose this development port to the internet.

If port 8000 is already occupied:

```powershell
.\.venv\Scripts\python.exe scripts\run_local.py --port 8001
```

After configuring an AWS deployment, `frontend/config.js` will point at that deployment. To return this folder to local mode, copy `frontend/config.local.example.js` over `frontend/config.js` before running locally. That file contains local defaults, not secrets. `config.example.js` instead illustrates cloud configuration; the deployment script writes the actual values.

## Run locally on Linux or macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python scripts/run_local.py
```

Open the same loopback URL. Python 3.12 must be installed; the application uses the standard `zoneinfo` database for India Standard Time. On Windows, the pinned dependency set includes timezone data.

Local application records and collected originals live in `.data/`, excluded from Git and the release ZIP. Browser aliases and saved child profiles live only in that browser. Cloud account subscriptions store the school, class, activity, account identifier, and optional verified email; they do not upload a child's nickname.

## What is implemented

### A parent view for each child

Save up to six local child profiles, each with an alias, school, and class. Choose today, tomorrow, or another civil school date, and choose regular classes or exams. The result can report:

- Physical, remote, closed, or unknown attendance, when supported.
- An exact reporting time separately from an earliest permitted start and latest permitted end.
- Exam and online-class instructions with their scope preserved.
- The evidence passages, source links, effective dates, and reasons an older notice was excluded.
- Incomplete, stale, conflicting, or unresolved evidence without presenting it as a confirmed timetable.

Absence of a notice never means “school is open.” Live mode begins unverified. You must configure and review actual sources before it can confirm an applicable instruction.

### Internal test scenarios

| Scenario | What it demonstrates |
| --- | --- |
| Delhi withdrawal | A genuine document can withdraw an earlier instruction; withdrawal alone does not establish reopening. |
| Primary online / senior physical | Children in different classes can receive different answers from the same set of notices. |
| Reopening with a start-time bound | “Not before 9 AM” is a constraint, not proof that every school reports at 9 AM. |
| Conflicting school and authority times | Contradictory instructions remain unresolved. |
| Exam exception | A synthetic regular-class closure can coexist with a separately scoped exam instruction. |
| Partial replacement | A synthetic update can replace one rule without erasing unrelated rules. |
| Stale source | Yesterday's successful check is not automatically current. |
| Unreviewed update | Newly collected text cannot silently publish an answer. |
| Source outage | A failed source check is visible and blocks a fresh confirmation. |

Historical notice text is based on linked public sources. Issue-time-of-day, observation, review, and health timestamps are explicitly simulated replay metadata. The original January 6 extension was not recovered: its reference-only placeholder has **no invented attendance rules**. Synthetic scenarios are labelled and never inserted into the live notice store.

### A reviewer desk

Reviewers can register schools and source hosts, check public listings, inspect original text, fill a guided interpretation, preview it, and publish or reject it with a reason. Exact supporting passages are required. A checked transcription, optional Bedrock draft and advanced JSON editor remain available. Scanned PDFs use asynchronous Textract on AWS. Local manual transcription remains available.

Evidence quotations must occur in the checked document text and on the cited page. Source, school, class, date, and document relationships are validated. Approval commits the notice, document status, and audit record together. An outdated editor cannot overwrite another reviewer's work. Approved interpretations remain immutable; corrections become new, explicitly linked records.

### Change notifications

The browser records changes it observes while the app is open. Signed-in cloud users can separately subscribe to a school/class/activity. The server monitors **today and tomorrow in Asia/Kolkata**, with separate baselines that survive midnight. A semantic outcome or verification-state change creates an in-app event; optional SES email requires an explicit subscription opt-in and a verified Cognito address.

A repeated closure after an intervening reopening is a new transition. Reprocessing the same transition does not create another in-app event. Email is delivered at least once: a crash after SES accepts mail can still produce a duplicate. Scheduled polling can miss an intermediate change that appears and disappears entirely between runs. This release does not claim browser push, SMS, WhatsApp integration, or exactly-once email.

### Two storage modes, one decision engine

Local mode uses SQLite and local evidence files. AWS mode uses DynamoDB and private S3. The same validated models and deterministic resolver run in both modes. AWS mode requires Cognito and cannot be switched into the local reviewer mode by a request header.

The cloud stack uses CloudFront, S3, API Gateway, Lambda, Cognito, DynamoDB, SQS, EventBridge, CloudWatch, and optional Bedrock/Textract/SES capabilities. [AWS_SETUP.md](docs/AWS_SETUP.md) gives the complete provisioning and post-deployment steps. Initial schedules, AI drafts, and application email are disabled until configured.

## Check the parent app

1. Open Home and add two profiles at Maharaja Agrasen Model School, one in Class 4 and one in Class 9.
2. Choose Save & check notices. Check the source links for each child.
3. Open My Children to check the two saved profiles.

Do not approve a historical circular as if it answered today's school arrangements. Its effective dates must remain historical.

## Testing

From the project root, install development dependencies using the same virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

Bash equivalent:

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

`scripts/verify.py` runs the tests and, if installed, SAM or CloudFormation linting. Backend tests use isolated databases, synthetic input, and mocked AWS calls. They do not send email or spend model/OCR credits. Both browser smoke scripts start their own isolated local server and require Chromium. The additional DOM integration check exercises the real frontend and API without testing browser layout. See the validation report for exact commands and current results.

AWS deployment is a separate verification stage. The source package can be built and validated locally without proving account-level Cognito, source-fetching, Textract, Bedrock, or SES access. Follow the deployment acceptance checks before inviting families.

## Scope and limitations

This is a complete runnable application for a **bounded, human-reviewed pilot**. It is not an official school service or a promise to discover every circular. A school may communicate privately, publish late, change its website, or make an ambiguous announcement. The application exposes those limits rather than filling them with a guess.

Initial live registration covers a Delhi authority and one school, with an explicitly synthetic school for replay. The reviewer can add further schools and sources. The current geography model expects a consistent district/state scope; broader multi-jurisdiction policy requires extending the model and reviewing its precedence rules before adding coverage.

Downloads are capped at 5 MiB, PDFs at 25 pages, extracted text at 140,000 characters, generic listing checks at 10 matching links, with bounded source-specific discovery configured separately, and one JSON record at 350,000 UTF-8 bytes. Ordinary API request bodies are limited to 300,000 bytes; the authorized upload endpoint permits 2,900,000 bytes for a base64-encoded original of at most 2 MiB. Collections stop with a visible error rather than silently ignoring records beyond the 1,000-record pilot query limit. This is intentional finite scope; expanding it requires pagination, indexing, and operational capacity work.

There is no technical design that guarantees “no new problems.” The protections here reduce specific failure modes and make uncertainty inspectable. Reviewers still need to check the actual originals, maintain the source registry, and resolve ambiguous orders with the school. User demand has not been established by parent interviews as part of this build.

## Project layout

- `frontend/` — responsive browser application, local artwork, Cognito PKCE, and reviewer tools.
- `backend/kal_subah/` — API, models, deterministic resolver, fixtures, source acquisition, storage, review service, jobs, and notifications.
- `backend/tests/` — decision, lifecycle, auth, fetching, transaction, and notification tests.
- `infra/` — AWS SAM/CloudFormation template and deployment defaults.
- `scripts/` — local runner, verification, optional local notification processing, and AWS configure/publish helpers.
- `docs/` — research, architecture, AWS setup, operations, validation, and screenshots.

The application code is MIT-licensed. Public circulars and third-party names remain under their original rights; this package links sources and includes short evidence excerpts, not a redistribution of their complete archives.
