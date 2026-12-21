# Kal Subah? · Who needs to catch the school bus tomorrow?

**A winter school planner for families in Delhi.** Compare each child's timetable, holidays, exam dates and school notices before setting the morning alarm.

[Open Kal Subah](https://kal-subah-winter.vercel.app/#today) · No account needed · Use fictional nicknames to try it

> **One cold Monday, two children, two different plans.** Aru's Class 4 lessons have moved online. Ani's Class 9 calendar still lists an exam. Should both children stay home?

A parent reading “regular classes suspended” could easily miss the line about examinations. Kal Subah checks each child and activity separately. Parents can see what to prepare, which source supports the plan and what still needs a call to the school.

| In the example family | What the parent sees | What to do tonight |
| --- | --- | --- |
| **Aru · Class 4** | Online classes planned for Monday | Charge the laptop and check the class link. |
| **Ani · Class 9** | Exam listed separately from lessons | Check the exam timetable for the venue and reporting time. |

These are illustrative family schedules from the walkthrough. Current school notices can change the result.

## Try it in a minute

1. Open the app and enter the sample family below.
2. Choose **Fill details**. Check that MAMS resolves to **Maharaja Agrasen Model School, Pitampura** and that the grades match. Select **Save & check notices**.
3. Open **Add timetable & calendar** for Aru. Check the term dates, paste the example timetable and choose **Fill from text**.
4. Pick a Monday within the term and add an online class for that date. Save the timetable. Give Ani the same weekly hours and add an exam on that Monday.
5. Ask about that date by name. Open **How this was worked out** on each card to compare the evidence. Expand **School notices** to see the last check, coverage issues and original public sources.

**Sample family**

```text
Aru is in Class 4 and Ani is in Class 9. Both go to MAMS.
```

**Sample timetable**

```text
Monday to Friday 7:50 am to 2:05 pm
```

You can also enter holidays, breaks and special working days, or import simple, non-repeating all-day events from an `.ics` calendar. Review the parsed dates and any skipped entries before saving.

| Ask the assistant | What to look for |
| --- | --- |
| “Does Aru have school tomorrow?” | Which timetable entry or notice applies to Aru's class? |
| “Are exams still happening if regular classes are suspended?” | Does an instruction explicitly cover exams? |
| “What are their regular school timings?” | Are the published hours different from a date-specific change? |
| “Are there any upcoming winter holidays?” | Which calendar lists the break, and does it apply to this campus? |

## Inside the 2 minute 58 second demo

The recorded walkthrough follows one family from setup to the next morning. The AWS segments visualize results from the deployed system. The family and timetable entries are examples.

| Time | What happens |
| --- | --- |
| 00:00–00:17 | A winter morning in Delhi. Historical NOAA weather data from Amazon S3 puts the school run in context. |
| 00:17–00:43 | Add two children in one sentence and check the campus match. |
| 00:43–01:14 | Save a weekly timetable, change one Monday to online classes and keep an exam separate. |
| 01:14–01:56 | Inspect the reasoning behind a plan, ask about Ani's exam and trace Christmas Day to the school calendar. |
| 01:56–02:10 | See four completed Amazon Textract jobs and their page counts. |
| 02:10–02:24 | Watch Amazon Bedrock interpret a real test question and see the document review totals. |
| 02:24–02:37 | See how Cedar checks whether the app can display a confirmed decision. |
| 02:37–02:58 | Reopen the saved schedules and see how the app handles an unavailable notice check. |

## How a plan becomes a confirmed answer

An annual calendar and a weekly timetable give parents a starting point even when the school has issued no new circular. A dated exception can change that plan. An exam needs its own check, since it may follow different instructions from regular classes.

```mermaid
flowchart TD
    A["Child, campus, date and activity"] --> B["Read timetable and calendar"]
    A --> C["Find matching school and authority notices"]
    B --> D["Compare dates, grades, exceptions and revisions"]
    C --> D
    D --> E{"Reviewed instruction resolves this activity?"}
    E -->|Yes| F{"Cedar permits confirmation?"}
    F -->|Yes| G["Confirmed decision with evidence"]
    E -->|No| H["Show the plan if available and flag uncertainty"]
    F -->|No| H
```

**Planned** means the schedule gives the family a reasonable expectation. **Confirmed** means a reviewed decision has also passed the release checks. If coverage is incomplete, sources disagree or a relevant exception remains unresolved, the parent can inspect the evidence and check with the school.

The application uses **Cedar**, an AWS open-source policy language, through `cedarpy`. The release rule is small enough to inspect directly.

```cedar
permit(principal, action == Action::"publishConfirmed", resource)
when { context.confirmed && context.fresh && context.cited && context.matched };
```

The application supplies these four facts. The decision must already be confirmed, coverage must be fresh, each evidence item must include a quotation and an HTTPS source, and at least one notice must match. Cedar enforces those conditions. It cannot establish whether the original notice is correct.

## Where AWS fits

Vercel serves the parent experience. AWS runs scheduled collection and private queries in the Mumbai region. The school scan continues when the parent's browser is closed.

```mermaid
flowchart TD
    T["EventBridge hourly schedule"] --> Q["SQS work queue"]
    Q --> W["Worker Lambda"]
    W -->|Read| S["Official public school and Delhi DoE pages"]
    W -->|Scanned pages| X["Amazon Textract"]
    X -->|Text for review| W
    W -->|Document review| B["Amazon Bedrock · Ergo 1.0"]
    W -->|Store documents and results| F["Private Amazon S3 storage"]
    P["Parent on Vercel"] -->|OIDC and AWS STS| L["Query Lambda"]
    L -->|Read school feed| F
    L -->|Interpret question| B
    L -->|Return evidence and intent| R["App decision logic and Cedar"]
    R --> P
```

| Component | Responsibility |
| --- | --- |
| **Amazon EventBridge, Amazon SQS and AWS Lambda** | Schedule hourly checks, distribute work by source and isolate repeatedly failing jobs in a dead-letter queue. |
| **Amazon S3 and Amazon Textract** | Store source documents and results privately. Extract embedded PDF text first and use asynchronous OCR for scans. Cache recognized text for review. |
| **Amazon Bedrock** | Run `global.amazon.ergo-1.0` to interpret questions and analyze selected documents. Check candidate claims against the original text, dates and applicable grades. |
| **Amazon DynamoDB** | Track daily allowances across visitors for questions, document analysis and OCR pages. |
| **AWS IAM and AWS STS** | Exchange Vercel's production identity for temporary permission to invoke the private query function. |
| **Amazon CloudWatch** | Record worker outcomes and monitor failed jobs. |
| **AWS CloudFormation and Boto3** | Provision infrastructure and connect the Python application to AWS services. |

Historical weather data comes from a separate public NOAA archive on Amazon S3. Temperature alone never determines school attendance.

## What ran on AWS

During a **20 December 2026** deployment test, the question “What time does school start tomorrow?” produced this Bedrock result.

```json
{
  "state": "ok",
  "intent": "timing",
  "day": "tomorrow"
}
```

The model identified what to look up. The actual start time still had to come from the timetable or an applicable notice.

| Observed result | Evidence |
| --- | --- |
| **93 documents** | Five school feeds and the Delhi education authority returned documents. Five feeds reported partial coverage, one completed its scan and one additional campus was waiting. |
| **8 completed AI reviews** | Five MAMS documents and three Modern School documents. These reviews yielded no new events in that run. |
| **18 pages with extracted text** | CloudWatch recorded four completed OCR jobs with 1, 2, 12 and 3 pages. The usage counter had reserved 26 pages. |
| **Production connection** | The deployed configuration returned `aws_pipeline = connected`. A separate Bedrock test verified model invocation. |

These are measurements from one run. They do not measure extraction accuracy or establish that every school published a notice.

## Coverage and privacy

- **Supported campuses** include Maharaja Agrasen Model School, Pitampura, Modern School Barakhamba Road, and Delhi Public School campuses at RK Puram, Mathura Road, East of Kailash and Vasant Vihar. Check the correct junior campus for younger DPS students.
- The collector follows public links on registered domains and checks relevant Delhi Directorate of Education pages. New campuses require a verified directory entry. Private WhatsApp groups and password-protected portals are outside the current scope.
- The app discards dated AWS feed decisions older than two hours. Broken links, scanned dates and missing instructions can leave a question unresolved. Browser alerts require the page to remain open.
- Family schedules are saved in the current browser. Changing a child's school or class clears that schedule. Imported files and pasted timetable text stay on the device. Structured details are sent to Vercel for checks.
- The question service screens known nicknames and common private information before model interpretation. Free text can still contain personal details. Use nicknames and omit student IDs, addresses and contact information. The global inference profile may process input outside India.

## Run locally

Use Python 3.12 or 3.13. The local parent preview can check public sources without an AWS account. Keep the local server on your own computer because it includes reviewer functionality.

### Windows PowerShell

```powershell
git clone https://github.com/ayushmanthehero-lab/Kal-Subah.git
Set-Location Kal-Subah
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
.\.venv\Scripts\python.exe scripts\parent_preview.py --collect --schools --port 8765
```

### macOS or Linux

```bash
git clone https://github.com/ayushmanthehero-lab/Kal-Subah.git
cd Kal-Subah
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/parent_preview.py --collect --schools --port 8765
```

Use the address printed in the terminal, usually `http://127.0.0.1:8765`. Keep the same browser and port to see saved profiles. Stop the local server with Ctrl+C.

### Run the automated tests

From the repository root in PowerShell, use the virtual environment created above.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

For a quick manual check, save a Monday online class for one child and an exam for another. Reopen the app, check that the entries remain separate and inspect the evidence on both cards.

## Deploy your own AWS and Vercel instance

<details>
<summary>Infrastructure, production settings and verification</summary>

### 1. Prepare the AWS account

Use AWS CLI v2 and an authorized deployment profile named `kal-subah`. The deployer needs permission to manage the stack resources, including IAM roles. Confirm the account, review the generated templates and set a spending alert before deploying.

**For a fork**, set `TEAM` and `PROJECT` in `scripts/aws_infra.py` to your own Vercel team and project slugs before generating templates. These values determine which production identity AWS trusts. The supplied region is `ap-south-1`.

```powershell
aws sts get-caller-identity --profile kal-subah --region ap-south-1
py .\scripts\deploy_aws.py --render
```

The render step creates review templates in `aws-build`. Deployment builds the Linux package, uploads it and creates or updates the `kal-subah-build` and `kal-subah-vercel` stacks.

```powershell
py .\scripts\deploy_aws.py --deploy
py .\scripts\deploy_aws.py --check
```

The default daily allowances are **20 question requests, 8 document requests and 30 OCR pages**, shared across visitors and reset at midnight in India. These allowances do not cap total AWS charges. Storage, logs, queues and compute can incur separate charges.

### 2. Publish the parent experience

The public deployment uses **`judge.py` as the deployed `app.py`**. The repository's root `app.py` expects a separate production configuration with Cognito. Keep the two entry points separate.

To build a clean parent-only staging directory on Windows, run this from the repository root. It copies tracked application files to a new temporary directory and leaves the checkout untouched.

```powershell
$site = Join-Path $env:TEMP ("kal-parent-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $site | Out-Null
git archive --format=zip --output="$site\source.zip" HEAD frontend backend/kal_subah judge.py
Expand-Archive -LiteralPath "$site\source.zip" -DestinationPath "$site\public"
Set-Location "$site\public"
Rename-Item judge.py app.py
Set-Content frontend\config.js 'window.KAL_SUBAH_CONFIG=Object.freeze({})' -Encoding ascii
Set-Content vercel.json '{"regions":["bom1"],"functions":{"app.py":{"maxDuration":60,"includeFiles":"{frontend/**,backend/**}"}}}' -Encoding ascii
@(
  'fastapi>=0.115,<1'
  'pydantic>=2.10,<3'
  'boto3>=1.35,<2'
  'PyJWT[crypto]>=2.10,<3'
  'cryptography>=44'
  'cedarpy>=4.8,<5'
  'pypdf>=6.21.4,<7'
  'tzdata'
  'uvicorn>=0.34'
) | Set-Content requirements.txt -Encoding ascii
```

Use Node.js LTS and link this staging directory to your Vercel project with `npx.cmd vercel@latest link`. Enable the team OIDC issuer. Set the following variables for **Production** using the outputs from the application stack.

| Vercel variable | CloudFormation output |
| --- | --- |
| `KS_AWS_ROLE_ARN` | `VercelRole` |
| `KS_AWS_QUERY_FUNCTION` | `QueryFunction` |

Keep system environment variables enabled. Deploy from the staging directory with `npx.cmd vercel@latest deploy --prod`. The production connection uses temporary credentials. Keep AWS access keys out of Vercel and Git.

### 3. Verify processing and manage costs

Open `/api/health` and `/api/config` on your deployment. Look for `aws_pipeline` set to `connected`. To verify model execution and feed processing, run these commands from the original repository directory. The model test consumes an allowance and can incur charges.

```powershell
py .\scripts\deploy_aws.py --test-bedrock
py .\scripts\deploy_aws.py --check
```

| Symptom | First check |
| --- | --- |
| `AccessDenied` | Confirm the CLI identity and inspect the first denied action or failed CloudFormation event. |
| `not_configured` | Check both production variables and redeploy Vercel. |
| `unavailable` | Check the team issuer, project slug, production identity and query function name. |
| OCR usage rises before a feed shows text | Inspect CloudWatch for `ocr_complete`. Subsequent scans can use cached results. |
| A school reports partial coverage | Open the source issues and check the original listing, date and campus. |

To pause monitoring, run `py .\scripts\deploy_aws.py --pause` with deployment permissions. Check the resulting stack state. Disconnecting Vercel alone leaves the schedule running. Stored objects and logs can continue to incur charges.

</details>

## Author and license

Built by **Ayushman Kumar** for families navigating winter school changes in Delhi. Released under the **MIT License**.
