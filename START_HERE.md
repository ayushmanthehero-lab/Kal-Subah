# Kal Subah 1.6.1 | Start here

For the multi-school preview run **Start_Checked_Parents.bat**. Read [PARENT_ASSISTANT.md](PARENT_ASSISTANT.md) for the school list, test prompts, limits and optional paid Ergo launcher. The instructions below describe older builds and other deployment modes.

---


# Parent answers update

Extract into a fresh folder. Close the earlier preview window before starting Preview_Parents.bat. Visit the address printed in the terminal. Refresh with Ctrl+F5. The no-charge preview copies the local database temporarily. If a different port is selected, saved family profiles may need to be entered again.

Try the six questions from the parent test. Fees are avoided for the new local reference answers and for completely unknown attendance. Each reply shows whether Bedrock assisted with wording. The preview disables Bedrock. Start_G_Drive.bat loads your existing settings and can start billable background work.

Regular hours come from the dated MAMS contact page reference. Holiday searches look for matching reviewed closure titles over 90 days. Timing changes use 14 days. Announcements use the last 30 days of reviewed class instructions. Results are limited to supported English question patterns and up to three matching notices per child. Check original sources for exceptions. No draft is converted to an approved notice by these searches.

**Start with [PARENT_PILOT.md](PARENT_PILOT.md) for this release.**

# Kal Subah | Windows setup, Mumbai AWS and Vercel

**Use this guide with Kal_Subah_Ergo.zip.** The instructions assume PowerShell, Python 3.13 locally, Python 3.12 inside Lambda, Mumbai (ap-south-1) and Amazon Ergo-1.0. Complete sections 1–2 before spending anything on cloud deployment. Stop at the first failed check.

| Goal | Sections | What you need |
|---|---|---|
| See the local app and historical examples | 1 | Python and internet for the package install |
| Use real Amazon Ergo | 2 | A Mumbai Bedrock key or authorized AWS identity |
| Enter and review actual school information | 3 | A trusted source and reviewer access |
| Publish the website | 4–7 | Node.js LTS, Vercel account, AWS CLI v2, SAM CLI, Docker Desktop |
| Enable alerts and manage cost | 8–9 | Verified email addresses and AWS billing access |

## Parent and staff access

Parents open Home at http://127.0.0.1:8765/ and press Ctrl+F5 once after upgrading. Use the same browser and port to keep saved profiles. Try "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS." Select Fill details, check the school and classes, then Save & check notices. My Children lets you edit profiles. Updates shows changes while the app is open. Only registered schools can be matched.

Never publish this local server. Anyone using it on your computer has local reviewer access.

Staff open http://127.0.0.1:8765/#admin and choose Sources. Select a source, choose Enable automatic checks, then Enable checks. Repeat for each school or authority you want to monitor. The normal local launcher checks enabled sources when due while it is running. Reload mode disables the local schedule. Cloud monitoring requires the AWS schedule. Automatic drafting can incur Bedrock charges. Staff still verify coverage and approve notices before the app confirms attendance. Parents do none of these steps.

## Existing installation on G drive

Stop your previous server with Ctrl+C. Extract Kal_Subah_Ergo.zip into a new folder such as G:\amazon hackathon\parent. Open kal-subah and double-click Start_G_Drive.bat. For this installation use the same launcher on subsequent runs.

The launcher uses your existing Python environment in G:\amazon hackathon\kal-subah\.venv and reads G:\amazon hackathon\kal-subah\.env. The first run copies the original database and evidence into a new private .data folder and checks the database. It never overwrites an existing database. Subsequent changes stay in the new folder. Keep this folder and all .env and .data files private.

Open http://127.0.0.1:8765/#admin and press Ctrl+F5. Choose Sources, Delhi Directorate of Education, then Check this source. Open Documents to review the results. Repeat for MAMS. A 404 can remain until the publisher restores a file. Acknowledge coverage only after resolving all relevant gaps. Confirm dates, classes, exams, contrary orders and quotes before publishing.

Automatic drafts are optional and billable. A long notice can use one Bedrock call per section, plus synthesis and possibly further reduction calls. More older notices may now be collected. To collect first without new automatic drafts, change AUTO_DRAFT_NOTICES to false in the active .env and restart. Existing draft jobs can take time. Draft with Bedrock is available for individual documents.

For a fresh installation without your G drive setup, follow section 1 below or use Start_Kal_Subah.bat. The G drive launcher is for your existing local installation only.

## Processing longer notices

Public PDF downloads are streamed into temporary storage. PDF extraction iterates over 20 pages at a time, keeping page markers. Long text is split into checksummed sections of 24,000 characters. The reviewer can step through sections or open the original. The app validates quotations against the complete text on approval.

New public downloads have resource safeguards of 64 MiB, 2,000 PDF pages and 8 million extracted characters. The entire extracted text can be held in memory during verification. The original staff upload, transcription and signed-in access rules still apply. Unsupported, encrypted or damaged files require review. Local scanned PDFs can require transcription. Cloud OCR requires the configured AWS services.

New public checks prioritize the configured recent window, then index matching older entries on the accessible listing. Older downloads may be reused for seven days when the listing is unchanged. Authenticated records and unlisted archives are outside coverage. Public listing page, bytes and host checks still apply. A source is never marked complete on a partial fetch.

Each document advances a stored check position. The normal local launcher resumes unfinished checks and queued drafts on restart. The AWS worker submits continuation messages for batches and long AI tasks. An interrupted individual file may restart from its beginning. If discovery fails before a snapshot is saved, run the check again. A browser wait timeout does not cancel the worker. Use Refresh desk to see progress. Retry missing PDFs once and temporary HTTP failures up to twice. The reviewer sees up to 40 unresolved links.

AI drafts are proposals. A large file uses verified excerpts from overlapping sections and can miss context. Cross-check against the original, including any scanned pages and late exceptions. No AI output can approve a notice. Local automatic draft work runs sequentially. Completed excerpts are cached against the document, section and model.

## Family setup with Amazon Ergo

Extract the ZIP into a fresh folder such as G:\amazon hackathon\parent. Open the kal-subah folder. Keep the old project and its local data separate. If already extracted, skip the Expand-Archive step and start in the new kal-subah folder.

For Amazon Ergo, copy .env.example to .env, remove the # before AWS_BEARER_TOKEN_BEDROCK and paste your private key after the equals sign. See section 2 of the setup guide. Double-click Start_Kal_Subah.bat. Use the same address and browser to see saved profiles. If another copy is running on port 8000, stop it first.

Try "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS." You can also try "Classes 4 and 9 at MAMS" without names. Choose Fill details, review the matches and select Save & check notices. You can correct any field. A new browser starts with family setup. Returning users can choose Add a child or Edit.

The preview sends your setup message to the server and, when configured, to Amazon Bedrock. The Mumbai endpoint uses a global inference profile that may process data outside India. Omit real names, addresses, contact details and student IDs. Local matching works for simple examples without a key and is labelled when used. A successful model preview says Amazon Ergo filled these details.

The app matches registered schools only. MAMS means Maharaja Agrasen Model School, Pitampura. If a school is missing or ambiguous, select it or ask an authorized reviewer to register its official source. Unverified attendance stays unknown.

Updates pre-fills the first saved profile. Choose another nickname to switch school and class. Review any existing subscriptions separately after changing a profile. Email still requires consent.

Optional paid automation for reviewers is off by default. Set AUTO_DRAFT_NOTICES=true in .env and restart, or pass AutoDraftNotices=true with the other SAM parameter overrides for AWS. New readable circulars collected from official websites can then go to Bedrock for a draft, including after OCR. This does not schedule collection, backfill old records, or publish notices. Review each draft against the original. Use manual review if a draft fails.

## 1. Run locally first

Install [Python for Windows](https://www.python.org/downloads/windows/) with the Python launcher. Python 3.13 is already present on the laptop checked. Version 3.12 is another option if you replace -3.13 below. Download the new ZIP to Downloads. Use a short fresh path outside OneDrive, because a local .env may hold credentials. The archive already contains the kal-subah folder.

```powershell
$zip = Join-Path $HOME 'Downloads\Kal_Subah_Ergo.zip'
$work = 'G:\amazon hackathon\parent'
if (Test-Path $work) { throw 'Use a fresh folder name for $work or skip extraction if already done.' }
Expand-Archive -LiteralPath $zip -DestinationPath $work
Set-Location (Join-Path $work 'kal-subah')
py -0p
py -3.13 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install --upgrade pip
& $py -m pip install -r backend\requirements.txt
& $py -m pip check
& $py scripts\run_local.py --port 8000 --open-browser
```

Keep that window open. On subsequent runs you can double-click Start_Kal_Subah.bat. If 8000 is reserved, use 8765 instead and substitute it below. Never forward or tunnel this local port. The loopback server grants reviewer access automatically. Close it with Ctrl+C.

Open [the application](http://127.0.0.1:8000) and [health](http://127.0.0.1:8000/api/health). Expect status ok, mode local and storage sqlite. In **Try historical demo**, select **Two children, different mornings**. For January 8, 2024 the Class 3 result is online and Class 9 is in person. These are archived records. In **Ask & Today**, add two sample aliases in the same school and ask about tomorrow. An unconfirmed response is appropriate until current notices and coverage have been verified. The Hindi switch translates selected prompts and verdicts only.

In every new PowerShell window, return to this folder.

```powershell
$work = 'G:\amazon hackathon\parent'
Set-Location (Join-Path $work 'kal-subah')
$py = '.\.venv\Scripts\python.exe'
```

## 2. Connect Amazon Ergo in Mumbai

The endpoint is Mumbai. Ergo requires a cross-region inference profile. From Mumbai choose **global.amazon.ergo-1.0**. Inference may run outside India. If India-only processing is required, leave Bedrock disabled until that requirement is addressed. Use test aliases and public notices. The parent assistant sends decision fields and approved phrase choices to Bedrock. Reviewer drafting can send the extracted document text and context. The app checks model wording against the resolved decision. A human must review any draft before publication.

1. Stop the app. Open [Amazon Bedrock](https://ap-south-1.console.aws.amazon.com/bedrock/home?region=ap-south-1). Verify that the selector says Asia Pacific (Mumbai). Open **API keys** and generate a **short-term** key in that region. It expires with the session, at most 12 hours. Your AWS identity must have model invocation access. The key alone cannot deploy AWS services.
2. Keep the key private. Never paste it into chat, GitHub, Vercel, a browser console or frontend/config.js. In the project folder run the following.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad.exe .env
```

Replace the file contents with these settings, substitute the key after the final equals sign, save as **.env** and close Notepad. An existing process environment variable takes precedence over the file. If you use authorized SDK credentials instead, omit the bearer-token line entirely.

```dotenv
APP_ENV=local
STORE_BACKEND=sqlite
AWS_REGION=ap-south-1
BEDROCK_REGION=ap-south-1
BEDROCK_MODEL_ID=global.amazon.ergo-1.0
ASK_RATE_LIMIT_PER_MIN=5
ASK_RATE_LIMIT_PER_HOUR=30
AWS_BEARER_TOKEN_BEDROCK=REPLACE_WITH_SHORT_TERM_KEY
```

3. Start the same server again. Use the project launcher because it loads .env. In a second PowerShell window run the folder commands from section 1, then the following. This requests a billable historical comparison.

```powershell
& $py scripts\cloud_check.py http://127.0.0.1:8000 --local
```

Expect **Validated Bedrock response** and both correct outcomes. A configured badge alone cannot prove inference succeeded. The ordinary replay screen uses the local rules and does not itself test Bedrock. To turn Bedrock off, remove the key and model ID from the file and environment and restart. A key alone can automatically select Ergo.

## 3. Use real notices responsibly

1. In **Reviewer desk**, review registered schools and sources. The example school is synthetic. The Delhi school and authority connectors are starting configurations, with no assurance the websites still work. For another school, register its exact name, district and official HTTPS source. Limit allowed hosts to the official domains you verified.
2. Select **Check this source**. Check the original listing and collected documents. A successful fetch alone does not establish coverage. If unavailable, leave the decision unconfirmed. The School desk can also upload an authorized original. Instructions for staff grants are in docs/SCHOOL_PORTAL.md.
3. Open the preserved circular. Confirm its issue date, school scope, effective dates, grade, regular class or exam, exact quoted evidence and timing. Distinguish a minimum start time from an exact reporting time. For scanned PDFs, cloud OCR uses Textract and can incur charges. Check its transcription. Use manual entry when necessary.
4. Use guided review, preview, verify and publish. Check for withdrawals and superseding notices. Acknowledge checked coverage only after resolving gaps for the relevant authority and school. Check **Sources & freshness**, then test the affected and unaffected grades. Never use test announcements for a real school.
5. Local data remains in .data and the current browser. Publishing a website does not migrate your SQLite records or browser profiles. Re-register and review genuine sources on the cloud deployment. A registered school does not imply an official partnership.

## 4. Install deployment tools and reserve your Vercel origin

Install [Node.js LTS](https://nodejs.org/), [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) and [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/). Start Docker with Linux containers. Reopen PowerShell and repeat the folder commands from section 1. No GitHub repository is needed for this route.

```powershell
node --version
npm.cmd --version
aws --version
sam --version
docker version
npm.cmd install -g vercel
vercel.cmd login
```

Check that Docker shows a server as well as a client. Create a minimal placeholder in a **separate** directory to obtain a stable production URL before configuring Cognito. This step publishes only the placeholder. Pick a unique project name, the correct account, framework Other, root ./ and no build command.

```powershell
$landing = Join-Path $work 'landing'
New-Item -ItemType Directory -Path $landing -ErrorAction Stop
Set-Content -LiteralPath "$landing\index.html" -Encoding ascii -Value '<!doctype html><title>Kal Subah</title><h1>Setup in progress</h1>'
Push-Location $landing
vercel.cmd --prod
Pop-Location
```

In Vercel, open your project's Settings and Domains. Copy the stable production domain. Use the HTTPS origin only, without a path or trailing slash. Avoid the unique per-deployment URL. Keep the same PowerShell session for sections 5–7.

```powershell
$origin = (Read-Host 'Paste your stable https://...vercel.app origin').Trim().TrimEnd('/')
if ($origin -cnotmatch '^https://[a-z0-9][a-z0-9.-]*[a-z0-9]$') { throw 'Check the production origin' }
```

## 5. Deploy AWS with SAM

Use an authorized deployment role with permission to provision this template, including IAM roles. Avoid root credentials. Use [AWS CLI login](https://docs.aws.amazon.com/cli/latest/reference/login/) for a supported console account, or your existing authenticated CLI profile. For IAM Identity Center use aws configure sso and aws sso login --profile PROFILE, then set $env:AWS_PROFILE to the profile name. Skip aws login if already authenticated. A Bedrock key in .env is unrelated to this step.

```powershell
$env:AWS_REGION = 'ap-south-1'
$env:AWS_DEFAULT_REGION = 'ap-south-1'
aws login --region ap-south-1
aws sts get-caller-identity
```

Check the account before proceeding. If SAM cannot use an aws login session, use an authorized IAM Identity Center or role profile supported by both tools. Create a billing alert before deployment. The following assumes a fresh stack. Use the same chosen settings for updates. The template automatically appends account and region to the Cognito prefix. Choose a different prefix if you already use this one.

```powershell
$stack = 'kal-subah-mumbai'
$prefix = 'kalsubah27'
$parameters = @(
  "AuthDomainPrefix=$prefix"
  "VercelOrigin=$origin"
  'EnableSchedules=false'
  'BedrockModelId=global.amazon.ergo-1.0'
  'BedrockRegion=ap-south-1'
)
sam validate --lint --template-file infra/template.yaml --region ap-south-1
if ($LASTEXITCODE) { throw 'SAM validation failed' }
sam build --template-file infra/template.yaml --use-container
if ($LASTEXITCODE) { throw 'SAM build failed' }
sam deploy --template-file .aws-sam/build/template.yaml --stack-name $stack --region ap-south-1 --resolve-s3 --capabilities CAPABILITY_IAM --confirm-changeset --no-fail-on-empty-changeset --parameter-overrides $parameters
if ($LASTEXITCODE) { throw 'Review the CloudFormation events before continuing' }
```

Read the change set before accepting. This creates billable resources. The stack includes API Gateway, Lambda, DynamoDB with continuous backups, S3, Cognito, queues, logs, alarms and a CloudFront distribution. The Vercel workflow leaves the CloudFront site unused. Scheduled collection and email are initially disabled. The revised template handles Vercel CORS, Cognito redirects and Ergo invocation permissions. Leave BedrockInvokeResourceArns at its default for this workflow. Do not run the separate CloudFront configuration helper afterward because it can change the login URLs. No AWS key belongs in Vercel.

## 6. Verify AWS before uploading the frontend

```powershell
$raw = aws cloudformation describe-stacks --stack-name $stack --region ap-south-1 --query 'Stacks[0].Outputs' --output json
if ($LASTEXITCODE) { throw 'Stack outputs unavailable' }
$out = @{}
($raw | ConvertFrom-Json) | ForEach-Object { $out[$_.OutputKey] = $_.OutputValue }
$api = $out['ApiUrl']
if (!$api) { throw 'ApiUrl missing' }
Invoke-RestMethod "$api/api/health"
Invoke-RestMethod "$api/api/readiness"
aws dynamodb describe-table --region ap-south-1 --table-name $out['TableName'] --query 'Table.TableStatus'
aws lambda get-function-configuration --region ap-south-1 --function-name $out['ApiFunctionName'] --query 'Environment.Variables.[STORE_BACKEND,TABLE_NAME,BEDROCK_REGION,BEDROCK_MODEL_ID]'
& $py scripts\cloud_check.py $api --origin $origin
```

Cloud health returns only status ok. Check for ACTIVE, dynamodb, the stack table name, ap-south-1 and global.amazon.ergo-1.0. The script checks the web origin, public API, schools, CORS preflight and an actual billable historical AI response. To test persistence separately, save a test school in a private test deployment, close the session and confirm a signed-in reviewer can retrieve it later. Readiness can remain unconfirmed until you review real sources.

## 7. Publish the real frontend and enable reviewer access

Use a new output directory on every build. The generator only copies public web assets and writes the API origin and browser headers. It refuses an existing output directory so it cannot accidentally mix files. The .vercel link below points to your placeholder project.

```powershell
$site = Join-Path $work ("site-" + (Get-Date -Format yyyyMMddHHmmss))
& $py scripts\static_site.py $api $site
if ($LASTEXITCODE) { throw 'Frontend generation failed' }
if (!(Test-Path "$landing\.vercel\project.json")) { throw 'Return to step 4 and link the correct project' }
New-Item -ItemType Directory -Path "$site\.vercel" -ErrorAction Stop
Copy-Item "$landing\.vercel\project.json" "$site\.vercel\project.json" -ErrorAction Stop
Push-Location $site
vercel.cmd --prod
Pop-Location
Start-Process $origin
```

Open the stable domain on a phone or in a private browser. Confirm that the registered school list loads, both historical grades work and no current decision appears without evidence. Sign up using your own email and verify the address. Use a password of at least 12 characters with uppercase, lowercase, a number and a symbol. In the [Mumbai Cognito console](https://ap-south-1.console.aws.amazon.com/cognito/v2/idp/user-pools?region=ap-south-1), locate the pool matching the stack output CognitoUserPoolId. Open the verified user and add only your trusted operator to **reviewers**. Sign out and sign back in for a fresh token. A normal parent must remain unable to publish notices. Configure school staff for their own school through the reviewer tools.

For future updates, repeat the folder commands, restore $stack, $origin, $prefix and $landing, read the outputs again and rebuild the static folder. Redeploy SAM for changes to Python or infrastructure. Keep your active schedule and email parameter choices when updating. If your production domain changes, update VercelOrigin through SAM.

## 8. Optional collection and email

Verify a sender in [Amazon SES Mumbai](https://ap-south-1.console.aws.amazon.com/ses/home?region=ap-south-1). In the SES sandbox verify the recipient too. Use only a consenting test address. The app also requires a signed-in user with a verified Cognito email. To enable schedules and email, replace the parameters from section 5 with the following and repeat the SAM deployment using the same built template if unchanged.

```powershell
$sender = Read-Host 'Verified SES sender address'
$parameters = @(
  "AuthDomainPrefix=$prefix"
  "VercelOrigin=$origin"
  'EnableSchedules=true'
  'BedrockModelId=global.amazon.ergo-1.0'
  'BedrockRegion=ap-south-1'
  "EmailFrom=$sender"
)
sam deploy --template-file .aws-sam/build/template.yaml --stack-name $stack --region ap-south-1 --resolve-s3 --capabilities CAPABILITY_IAM --confirm-changeset --no-fail-on-empty-changeset --parameter-overrides $parameters
```

For a domain identity instead of an individually verified sender, supply SesIdentityArn for the authorized domain identity too. Source runs default to every 15 minutes for sources with reviewer monitoring enabled. Notification runs default to every 5 minutes. In **Updates**, choose **Follow these updates** and opt into email. A subscription establishes a baseline for today and tomorrow. It does not itself trigger a change email. On a dedicated test school, review a genuine change in attendance or time, check the previous and updated instructions, confirm delivery in the inbox and check the SES delivery status. If only schedules are wanted, omit EmailFrom on a fresh stack. Verify the deployed configuration after a change.

## 9. Troubleshooting, tests and shutdown

| Symptom | What to check |
|---|---|
| No school choices | Check /api/schools. If using a local server, restart once and check the terminal. If deployed, check the function logs, DynamoDB and Vercel origin. |
| Local fallback or AccessDenied | Generate an unexpired Mumbai key, confirm model access and check for a stale shell variable. Restart after .env changes. For AWS check the Lambda role and organization rules on global inference. The model may also time out or produce phrasing the validator rejects. |
| Login redirect error | Use the exact stable HTTPS origin. Cognito needs a trailing slash in callback and sign-out URLs. The template adds it. CORS uses the origin without that slash. |
| SAM fails | Inspect CloudFormation Events for the first failure. Check permissions, Linux Docker, available disk space and account limits. Do not repeatedly deploy a failed stack. |
| Site displays the placeholder | Verify the domain, team, project link and that you deployed the generated site directory. Never deploy the project root. |
| No new notices | Source coverage needs successful checks and human review. Examine failed source jobs and changed website layouts. Missing evidence cannot establish attendance. |
| Windows cannot install packages | Use a fresh Python 3.13 64-bit environment, check internet and proxy settings and run pip check. The shell commands avoid activation and global pip changes. |

Run these tests from the project root. Close any existing session with real AWS credentials if you are using a separate QA environment. Browser tests start isolated servers and create synthetic records. Adjust the Chrome path if required.

```powershell
& $py -m pip install -r requirements-dev.txt
& $py -m pytest -q
& .\.venv\Scripts\cfn-lint.exe -t infra/template.yaml -r ap-south-1
$chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
& $py scripts\smoke_browser.py --browser $chrome --output ..\browser-results
& $py scripts\smoke_launch.py --browser $chrome --output ..\launch-results
```

**Cost and data.** Use [AWS Budgets](https://console.aws.amazon.com/billing/home#/budgets) with actual and forecast alerts. Alerts and instance-local rate limits do not cap spend. The public assistant can incur charges, so use a test account, monitor CloudWatch and set account-appropriate throttles before sharing widely. Even when idle, storage, backups and alarms may cost money. Short-term keys expire, while deployed IAM roles continue to work. Keep .env, .data, .venv and browser profiles private.

Stop the local server with Ctrl+C. To pause collection, redeploy with EnableSchedules=false. To retire the cloud pilot, first export needed data, stop publishing the Vercel site and review the CloudFormation stack in Mumbai. Only if you intend to remove it, run **sam delete --stack-name kal-subah-mumbai --region ap-south-1** and review the prompts. Check retained S3 buckets, object versions, DynamoDB tables, Cognito pools, logs, SAM artifacts and billing separately. Deleting a frontend does not shut down an API.

## References

- [AWS Ergo model card and supported regions](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html)
- [Generate a Bedrock key](https://docs.aws.amazon.com/bedrock/latest/userguide/api-keys-generate.html)
- [SAM container build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-build.html) and [deploy](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-deploy.html)
- [Vercel production CLI](https://vercel.com/docs/cli/deploy)
- [SES sender and recipient requirements](https://docs.aws.amazon.com/ses/latest/dg/verify-addresses-and-domains.html)
