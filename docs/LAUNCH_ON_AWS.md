> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Launch Kal Subah as an independent public-source pilot

This guide takes the source package to an AWS-hosted application. The first
service is operated by **you as the reviewer of public school notices**. It does
not require a cooperating school, and it must not present itself as an official
school or Delhi government service. A reachable school website is a data source,
not an endorsement or proof that every announcement is public.

**Hosting and dependable school coverage are separate milestones.** The launch
helper can build the app, provision its AWS resources, configure login and
publish the frontend. You then collect actual sources, review their scope and
documents, and verify the parent answers before inviting families. Until that
work is done, the app should continue showing that attendance is unconfirmed.

No AWS deployment or successful live crawl from this development environment is
being claimed by this guide. The current environment could read public source
information through research tools, but the application fetcher's DNS requests
to the school source failed. Run the source acceptance checks from your AWS
environment and retain their actual results.

## 1. What you need

- Your AWS account and a signed-in session permitted to create the resources in
  `infra/template.yaml` through CloudFormation.
- A dedicated stack name, such as `kal-subah-pilot`.
- A login-domain prefix you have chosen for this deployment, such as
  `kal-subah-ayushman`. It must be 3–24 lowercase letters, digits or hyphens,
  start with a letter and end with a letter or digit. The template appends the
  account and Region to form the Cognito hosted-login domain.
- Time to operate the review queue. Public-source polling does not approve new
  interpretations automatically.

Use **AWS CloudShell in `ap-south-1` (Mumbai)** for the instructions below. This
lets a Windows user deploy from the AWS console without setting up WSL or Docker.
AWS documents CloudShell as an Amazon Linux 2023 environment with AWS CLI, SAM
CLI, Python and Boto3 available; versions change, so check the actual session.
See [AWS CloudShell software and specifications][cloudshell].

For a local Windows preview, use the [Windows/local quick start in the
README](../README.md#run-locally-on-windows). A local preview does not require an
AWS account. The commands are also repeated in section 8 below.

## 2. Upload the package into CloudShell

Open CloudShell from the AWS console. Choose **Actions → Upload file** and upload
the project ZIP downloaded from this chat. Replace the example ZIP name in the
next command with the actual uploaded filename:

```bash
unzip Kal_Subah_Launch_Pilot.zip -d kal-subah-launch
cd kal-subah-launch/kal-subah
```

If the ZIP has a different top-level directory, enter the directory that contains
`backend`, `frontend`, `infra`, and `scripts`. Use a fresh extraction directory
instead of overwriting a previous deployment checkout.

Check the tools:

```bash
aws --version
sam --version
python3.12 --version
```

The Lambda template uses **Python 3.12**. Amazon Linux 2023's system `python3`
remains Python 3.9 even when newer interpreters are installed. Do not change the
system Python symlink. AWS documents installing named Python versions alongside
the system runtime in [Python on Amazon Linux 2023][alpython].

If `python3.12` is absent in this CloudShell session, install its named packages:

```bash
sudo dnf install -y python3.12 python3.12-pip
python3.12 --version
```

Create an isolated environment outside the project directory, then install the
project's pinned dependencies:

```bash
python3.12 -m venv ~/kal-subah-venv
~/kal-subah-venv/bin/python -m pip install -r backend/requirements.txt
```

Keep using the explicit interpreter path in the commands below. No shell
activation is necessary. If SAM CLI is absent or rejects a documented option,
use AWS's [SAM CLI installation instructions][saminstall], then rerun the tool
checks. The helper does not install or modify system tools for you.

## 3. Run the read-only launch preflight

```bash
~/kal-subah-venv/bin/python scripts/launch_aws.py \
  --region ap-south-1 \
  --stack kal-subah-pilot \
  --auth-prefix kal-subah-ayushman
```

This command does **not** deploy. It checks local tools, the AWS session and
whether the named stack already exists. It lists the resource types declared by
the template and reports the proposed schedule setting.

Confirm that the AWS console account, printed account suffix, Region and stack
are the ones you intend to use. The resource plan includes the website's private
S3 origin and CloudFront distribution; API/Lambda functions and their service
roles; a Cognito user pool; DynamoDB; evidence storage; SQS; and monitoring.

This service is not guaranteed to be free. Storage/versioning, DynamoDB backups,
requests, logs, alarms and account activity can incur costs. Scanned-document
collection can call Textract. Optional AI drafts and application email have
their own usage charges if enabled later. Check your AWS billing settings and
use the [AWS Pricing Calculator][calculator] for your expected traffic. The
helper supplies a resource plan, not a price quotation or spending cap.

An account can pass identity checks but still lack a permission needed to create
one resource. CloudFormation will report that permission failure during the
actual deployment. Do not treat preflight as a proof of every future permission.

## 4. Perform the explicit deployment

After reviewing the plan, run the same command with `--deploy`:

```bash
~/kal-subah-venv/bin/python scripts/launch_aws.py \
  --region ap-south-1 \
  --stack kal-subah-pilot \
  --auth-prefix kal-subah-ayushman \
  --deploy
```

The helper performs these steps in order:

1. Runs preflight again.
2. Builds the Python 3.12 functions with native SAM build, without assuming
   Docker is available. CloudShell supplies the Linux build environment.
3. Checks the stack again, then invokes SAM deployment with the explicit stack,
   Region and parameter values. Rollback on deployment failure remains enabled.
4. Runs `scripts/aws_configure.py` to set Cognito callback/logout URLs and write
   public frontend configuration.
5. Runs `scripts/aws_publish.py` to upload the frontend to the private origin.
6. Waits for the returned CloudFront invalidation, then checks the public website
   and API health endpoint before printing completion.

SAM uses CloudFormation for deployment and supports explicit parameter
overrides, rollback and change-set behavior. See the official [SAM build][build]
and [SAM deploy][deploy] references for these options. The helper isolates its SAM
configuration so a previously saved `samconfig.toml` cannot silently redirect this
operation or replace its parameters.

The helper does **not** create an IAM user, create parent/reviewer accounts,
create an SES identity, configure a Bedrock model or send application email. The
CloudFormation template does create the service roles and login user pool needed
by the application.

If any step fails, the helper stops with a nonzero exit code and the actual step
that failed. A timeout does not prove that an AWS operation was cancelled. Check
the stack's Events and current Status before retrying. If provisioning succeeded
but configuration or publishing failed, the recovery commands are documented in
[AWS_SETUP.md](AWS_SETUP.md); do not create another stack to hide the failure.

## 5. Give your own operator account reviewer access

Open the printed website and use its normal Cognito sign-up/sign-in flow. You
will verify your own email as part of that flow. The deployment helper never
performs registration or sends an invitation for you.

In **CloudFormation → your stack → Outputs**, find `CognitoUserPoolId`. Open that
pool in Cognito, find your exact user, and add that user to the existing
`reviewers` group. This is the **app operator** role; it does not establish that
the account represents a school. Sign out of the app and sign in again so the
new token contains the group membership.

Only grant this role to a person authorized to operate the review queue. Ordinary
parent accounts should remain outside the group. Open **Reviewer desk** and check
that the private tools are available; check an ordinary parent account separately
to confirm it cannot access those tools.

## 6. Establish real public-source coverage

### Optional network check before collecting

This command performs public listing discovery only. It does not open a
database, store originals, approve notices or change source health:

```bash
~/kal-subah-venv/bin/python scripts/check_live_sources.py \
  --source mams-circulars --source delhi-doe --json
```

A nonzero exit code means at least one source could not be checked. A DNS error,
HTTP failure, changed page format, missing pagination page or ambiguous PDF
wrapper is reported as a failure. Do not work around certificate or host checks;
inspect the official source and correct the connector or its reviewed registry.

### Collect through the deployed review desk

The cloud application has its **own** database and source registry. A successful
CloudShell discovery does not mark the application's sources healthy. In
**Reviewer desk**, inspect the source settings, run a source check, wait for its
job, then examine the collected originals and coverage metadata.

The built-in public integrations have these explicit boundaries:

| Source | Discovery behavior | What it does not establish |
| --- | --- | --- |
| MAMS public circular archive | Traverses advertised pages and checks row/page consistency; selects recent publication dates, initially 90 days | Private messages, a complete timetable, or expiry of an older instruction |
| Delhi DoE public circular index | Reads visible dated entries matching the configured title keywords and resolves supported public document wrappers | Authenticated circulars, the complete 90-day archive, or every possible relevant title |

The actual [MAMS circular page][mams] exposes multiple pages. Its Previous/Next
controls can point outside the valid page range, so the connector uses the
advertised totals rather than following those controls indefinitely. The [Delhi
public index][doe] explicitly distinguishes public circulars from ones requiring
login. These are reasons to keep coverage visible and reviewed.

For the first school, collect and review the older documents still needed for
its current baseline: normal term calendar, ordinary timings, holidays and
applicable exam instructions. The recent discovery filter is **not** permission
to discard an older order that remains in force. If reliable baseline information
is not public or cannot be established, retain the app's unconfirmed answer.

Review new document interpretations, exact quotations, class scope and effective
dates. Acknowledge coverage only after checking the actual source boundary.
Review does not authorize impersonating the school, inventing an instruction or
resolving a genuinely ambiguous order by guesswork.

### Optional isolated local collection

For debugging the collection pipeline without changing AWS data:

```bash
~/kal-subah-venv/bin/python scripts/check_live_sources.py \
  --source mams-circulars --collect \
  --data-dir ~/KalSubah-data --json
```

This is an explicit write: the existing service pipeline stores originals and
pending records in the named local directory. It never approves them. Keep that
directory outside the source checkout and release ZIP. It is separate from the
deployed DynamoDB/S3 data.

## 7. Turn on monitoring after source review

There are two controls:

- Stack parameter `EnableSchedules`: permits the scheduled AWS jobs to run.
- Each source's `monitor_enabled`: selects the sources those jobs should check.

A new deployment leaves schedules and the sources' monitoring flags off.
After reviewing the sources, enable the AWS schedule with this explicit update:

```bash
~/kal-subah-venv/bin/python scripts/launch_aws.py \
  --region ap-south-1 \
  --stack kal-subah-pilot \
  --update --enable-schedules --deploy
```

Reload the application so it reads the new schedule setting. In **Reviewer desk
→ Sources**, select each reviewed source and click **Enable automatic checks**.
The button is disabled until the installation's AWS schedule is enabled. Sources
whose monitoring flag remains off are not collected by the scheduled job. Use
**Pause automatic checks** to stop scheduled collection for one source.

Updates preserve all current parameter values. Without `--enable-schedules`, an
update preserves the existing schedule setting; it does not unexpectedly turn
monitoring off. A normal code update is therefore:

```bash
~/kal-subah-venv/bin/python scripts/launch_aws.py \
  --region ap-south-1 \
  --stack kal-subah-pilot \
  --update --deploy
```

The helper refuses an existing stack without `--update`, a non-Kal Subah stack,
an update that changes the login-domain prefix, or parameters whose old values
cannot safely be recovered. It reports the blocker instead of resetting values.

Before inviting families, perform an actual cloud acceptance run:

- Verify a real document reaches the review queue and its original is readable.
- Approve only an interpretation you have checked against that original. Confirm
  the applicable and excluded classes/dates produce the intended answers.
- Verify an incomplete time instruction remains incomplete in the parent view.
- Verify source-check failures and pending changes make uncertainty visible.
- Follow a school/class with a normal account and inspect an applicable update.
  Keep email disabled until SES and verified-recipient behavior have been tested.
- Review worker errors, queue failures and CloudWatch alarms. Monitor staffing
  must match the app's freshness window; polling is not a substitute for review.

Use an isolated test school for invented scenarios. Do not publish synthetic
closures under a real school's name merely to produce an alert.

## 8. Windows local quick start

From the extracted project's directory in PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe scripts\run_local.py
```

Open `http://127.0.0.1:8000`. The local reviewer session is for your computer;
do not expose this development server as the public deployment. If you used the
same checkout to publish AWS, restore the local config from
`frontend/config.local.example.js` into `frontend/config.js` before a local-only
preview, so it does not point to your cloud API.

To inspect the isolated local collection above, set its directory before running
the local server:

```powershell
$env:DATA_DIR = "$env:USERPROFILE\KalSubah-data"
.\.venv\Scripts\python.exe scripts\run_local.py
```

CloudShell-local records are on CloudShell, not on your Windows computer. Use
the matching directory only in the environment where collection was performed.

## 9. Operational limits to keep visible

The release is a bounded independent pilot, not a nationwide directory or an
official school service. It has no automatic access to private WhatsApp groups
or school-management accounts. Public notices can arrive late, disappear, or
change format. Keyword filters and a recent publication window need operator
review. AI-generated draft extraction does not approve a notice.

The current queue/store, document-size, source-fetch and query limits are
intentional and described in [OPERATIONS.md](OPERATIONS.md). Scale work is needed
before supporting many schools or large archives. The hosting endpoint check
does not verify every Cognito, OCR, notification, timezone or source scenario in
your account; the acceptance run above is required before relying on those paths.

CloudFormation retains important data resources by design. Deleting the stack
does not necessarily remove retained S3 evidence or DynamoDB data, and retained
resources can continue to cost money. Review the template's retention settings
and your data-retention needs before cleanup.

## Official references

- [AWS CloudShell environment and preinstalled tools][cloudshell]
- [Python versions on Amazon Linux 2023][alpython]
- [SAM CLI installation][saminstall]
- [SAM build options][build]
- [SAM deploy options][deploy]
- [AWS Pricing Calculator][calculator]
- [MAMS public circular listing][mams]
- [Delhi DoE public circular index][doe]

[cloudshell]: https://docs.aws.amazon.com/cloudshell/latest/userguide/vm-specs.html
[alpython]: https://docs.aws.amazon.com/linux/al2023/ug/python.html
[saminstall]: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html
[build]: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-build.html
[deploy]: https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-deploy.html
[calculator]: https://calculator.aws/
[mams]: https://agrasenschool.com/e_circular.php
[doe]: https://www.edudel.nic.in/mis/misadmin/frmCircular.aspx
