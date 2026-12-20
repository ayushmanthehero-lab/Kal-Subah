> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Deploy Kal Subah on AWS

> **Version 1.1 entry point:** use [LAUNCH_ON_AWS.md](LAUNCH_ON_AWS.md) for the CloudShell launch helper and current source-acceptance steps. This document remains the detailed infrastructure reference.

This guide deploys the application from the source ZIP. It covers Windows PowerShell first and Bash second. **The project has not been deployed into your AWS account as part of preparing these files.** Local application tests, SAM validation, and an AWS deployment are different checks.

Live mode starts without approved current instructions; historical replay is separate and remains labelled historical.

## 1. What the stack creates

| Component | Purpose |
| --- | --- |
| Private S3 website bucket and CloudFront | Host the browser application over HTTPS. CloudFront signs origin requests using origin access control. The S3 bucket is not public. |
| API Gateway HTTP API and Python 3.12 Lambda | Serve explicit public decision/read routes and authenticated account/reviewer routes. |
| Cognito user pool, public browser client, and hosted login | Email-verified sign-up; authorization-code flow with PKCE; no client secret in the browser. |
| DynamoDB | Versioned records, source health, reviewed notices, subscriptions, notification history, and audit events. On-demand capacity and point-in-time recovery are enabled. |
| Private, versioned S3 evidence bucket | Keep the fetched bytes identified by their content hash. |
| SQS job queue, ingestion Lambda, and dead-letter queue | Fetch and process evidence asynchronously; collect scanned-PDF OCR results. |
| EventBridge schedules | Check opted-in sources and evaluate today's and tomorrow's live subscriptions in Asia/Kolkata. Both schedules are disabled for the first deployment. |
| CloudWatch | Retained logs plus alarms for queue backlog, failed jobs, and function errors. |
| Optional Bedrock and SES permissions | Draft extraction using a model you select; email from a verified sender to subscribers who opted in. |

The worker can use Textract for scanned PDFs. There is no automatic publication step. A reviewer must verify the text, scope, evidence, and dates before a notice affects live decisions.

AWS usage can incur charges, including storage, point-in-time recovery, alarms, OCR, model calls, and email. The stack does not assume that your account has free credits. Check the [AWS pricing calculator](https://calculator.aws/) for the account and Region you will use. The default deployment leaves model calls and application email unconfigured and scheduled work disabled.

## 2. Install the prerequisites

Install these using their official instructions:

1. **Python 3.12** — [Python downloads](https://www.python.org/downloads/).
2. **AWS CLI v2** — [AWS installation guide](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html).
3. **AWS SAM CLI** — [SAM installation guide](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html).

No Node.js or frontend package manager is needed. The frontend contains ordinary HTML, CSS, JavaScript, and local assets. Running the app locally does not require Docker. The pinned Python requirements include `tzdata` so Windows can resolve the `Asia/Kolkata` time zone without relying on a system time-zone database.

For **AWS packaging on Windows**, install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) and use Linux containers for the `sam build --use-container` command below. Dependencies such as `cryptography` must be packaged for Linux Lambda, not copied from a Windows virtual environment. A native Linux x86-64 builder with Python 3.12 can use the Bash build without Docker; an AWS CloudShell environment with the matching Python/SAM prerequisites is another build location. Confirm Python 3.12 is present rather than assuming the environment's default interpreter matches Lambda. See [SAM build](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/sam-cli-command-reference-sam-build.html).

Use an AWS profile authorized to create this stack's resources. AWS IAM Identity Center/SSO or a temporary-role profile is preferable to placing access keys in files inside the project. The deploying identity needs CloudFormation access and permissions to create/pass the project IAM roles and manage Lambda, HTTP API, Cognito, S3, CloudFront, DynamoDB, SQS, EventBridge, CloudWatch Logs, and alarms. The SAM deployment also needs an artifact bucket. It is not necessary to place AWS credentials in `frontend/config.js`.

The examples use **Mumbai (`ap-south-1`)** and stack name **`kal-subah`**. Use a unique `AuthDomainPrefix` when creating a second deployment in the same account and Region. The hosted-login prefix and named CloudFront policies must be unique.

## 3. Windows PowerShell: install Python dependencies and authenticate

Extract the ZIP, open PowerShell inside the `kal-subah` project folder, and run:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
aws --version
sam --version
```

If your organization uses IAM Identity Center, configure and sign in to a profile:

```powershell
aws configure sso --profile kal-subah
aws sso login --profile kal-subah
$env:AWS_PROFILE = "kal-subah"
$env:AWS_DEFAULT_REGION = "ap-south-1"
aws sts get-caller-identity
```

If you already use another working AWS profile, set `AWS_PROFILE` to that profile instead. Do not run `configure sso` if your account does not use SSO; use your account's approved temporary-role/profile setup. The identity command shows which account you are about to deploy into.

Build and deploy from the infrastructure directory:

```powershell
Push-Location infra
sam validate --lint --region ap-south-1
sam build --use-container --no-cached
sam deploy --guided
Pop-Location
```

Use the guided settings in section 5. Keep the PowerShell session open so the AWS profile remains selected.

## 4. Bash: install Python dependencies and authenticate

From the extracted project directory:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
aws --version
sam --version
```

For an IAM Identity Center profile:

```bash
aws configure sso --profile kal-subah
aws sso login --profile kal-subah
export AWS_PROFILE=kal-subah
export AWS_DEFAULT_REGION=ap-south-1
aws sts get-caller-identity
```

Use your existing temporary-role/profile mechanism if SSO is not how your account is configured. Then:

```bash
cd infra
sam validate --lint --region ap-south-1
sam build --no-cached
sam deploy --guided
cd ..
```

## 5. First deployment settings

`infra/samconfig.toml` supplies starter values. During `sam deploy --guided`, use:

| Setting | Initial value |
| --- | --- |
| Stack name | `kal-subah` |
| AWS Region | `ap-south-1`, or your chosen supported Region |
| `AuthDomainPrefix` | `kal-subah`; choose another lowercase prefix for another stack |
| `EnableSchedules` | `false` |
| `SourceCheckSchedule` | `rate(15 minutes)` |
| `NotificationSchedule` | `rate(5 minutes)` |
| `BedrockModelId` | Leave empty |
| `BedrockRegion` | Leave empty |
| `BedrockInvokeResourceArns` | Leave empty |
| `EmailFrom` and `SesIdentityArn` | Leave empty |
| `AlarmTopicArn` | Leave empty, or use an existing operational SNS topic you control |
| `LogRetentionDays` | `14` |
| Allow SAM to create IAM roles | Yes, using `CAPABILITY_IAM` |
| Confirm changes before deploy | Yes |
| Save arguments to configuration | Yes |

SAM can ask whether to permit the API's unauthenticated routes. Public school/source reads, historical scenarios, and decision calculation are intentional. The private `/api/admin/{proxy+}` and `/api/me/{proxy+}` routes use a Cognito JWT authorizer, and reviewer actions additionally require the `reviewers` group in backend code. There is no unauthenticated catch-all integration. Inspect the proposed CloudFormation changes and then let the deployment complete.

CloudFront creation can take several minutes. When the stack finishes, it displays output URLs and resource identifiers. The website can initially return an S3 error until the frontend is uploaded in the next step.

## 6. Configure Cognito's final URL and upload the frontend

Run these commands from the project root **after the stack has finished**.

PowerShell:

```powershell
.\.venv\Scripts\python.exe scripts\aws_configure.py --stack-name kal-subah --region ap-south-1
.\.venv\Scripts\python.exe scripts\aws_publish.py --stack-name kal-subah --region ap-south-1
```

Bash:

```bash
.venv/bin/python scripts/aws_configure.py --stack-name kal-subah --region ap-south-1
.venv/bin/python scripts/aws_publish.py --stack-name kal-subah --region ap-south-1
```

The configuration script reads stack outputs, updates the public Cognito client's allowed callback/logout URL to the CloudFront origin with a trailing `/`, and writes the browser configuration. The publishing script uploads the static files with their content types and cache headers and invalidates the CloudFront cache. These commands make changes in the AWS account selected by your profile; they do not require you to paste credentials into the project.

The deployment deliberately starts Cognito with `http://localhost:8000/` as a placeholder callback. The final origin is not known until CloudFront exists. Keeping callback setup separate avoids a CloudFormation dependency cycle between authentication, API CORS, and the website. The script preserves the existing public-client settings when updating URLs, including these scopes:

```text
openid email profile aws.cognito.signin.user.admin
```

The browser uses the authorization-code flow with PKCE, never an implicit grant or a browser client secret. The last scope permits the backend to obtain the signed-in user's verified email through Cognito `GetUser`; it does not grant the application operator privileges. See [Cognito app-client settings](https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-client-apps.html) and [PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html).

Re-run both scripts after an infrastructure update that changes URLs or client settings. The post-deployment Cognito URL update is intentional configuration outside the original template; reapplying it also repairs a callback restored by a later stack update.

The generated browser file contains public identifiers only:

```javascript
window.KAL_SUBAH_CONFIG = {
  API_BASE: "https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com",
  AUTH_MODE: "cognito",
  COGNITO_DOMAIN: "https://YOUR_PREFIX.auth.ap-south-1.amazoncognito.com",
  CLIENT_ID: "YOUR_PUBLIC_COGNITO_CLIENT_ID",
  REGION: "ap-south-1"
};
```

Those example values are placeholders. Let the script obtain the real values. The deployed API's CORS policy allows its own CloudFront origin, not every website or a local development server.

## 7. Create the first reviewer

1. Open the `WebsiteUrl` displayed by the stack and use **Sign in** to reach the Cognito page.
2. Sign up with your email address and verify it using Cognito's code.
3. In the AWS Cognito console, open the stack's user pool, locate your verified account, and add that account to the **`reviewers`** group.
4. Sign out of the application and sign in again to obtain an access token with the updated group membership.

For the CLI equivalent, copy the exact user-pool ID and the user's **Username** from the Cognito console. The username may be an internal identifier rather than the displayed email:

```text
aws cognito-idp admin-add-user-to-group --user-pool-id YOUR_USER_POOL_ID --username YOUR_COGNITO_USERNAME --group-name reviewers --region ap-south-1
```

Ordinary users can register and manage their own subscriptions. Registration never automatically makes someone a reviewer. The local development admin token is not accepted by the AWS runtime.

## 8. Establish live coverage

Open the reviewer area and inspect the registered sources. The initial data includes labelled historical examples and source registrations; registration is not evidence of a successful current check.

For a new school, use the authenticated reviewer API in this order: `PUT /api/admin/schools/{school_id}` with its name, district, state, `source_ids: []`, and `expected_version: 0`; register its official source through `PUT /api/admin/sources/{source_id}`; then update the school using its returned version and the verified source IDs. This order avoids making either initial record depend on an uncreated record. Source and school geography must match; a school-specific source can belong only to that school. [OPERATIONS.md](OPERATIONS.md) includes the request shape. The browser's school choices come from the API, so a newly registered school does not require a frontend rebuild.

For each source you intend to monitor:

1. Verify the official issuing website and choose a **notice-listing page**, rather than a single old PDF. A single document cannot establish whether a newer instruction exists.
2. Configure the exact allowed hosts, the listing URL, a bounded document-link pattern, jurisdiction, and school scope. A school source must belong to a registered school.
3. Run **Check source** and inspect its job status. Review all discovered relevant documents and any fetch errors. The pilot enforces download, page, and link-count limits; a broad listing that exceeds them must be narrowed and checked again.
4. For each document, use the collected-original download to inspect the stored evidence, check extracted text or a manual transcription, and prepare a notice using the JSON editor. AWS returns a private S3 download URL valid for 60 seconds; request another if it expires. Bedrock is optional.
5. Confirm issue/effective dates, grades, activities, school/jurisdiction scope, exact evidence passages, and explicit withdrawal/replacement relationships. Approve or reject with a review note.
6. Acknowledge the source's bounded coverage after the initial listing review. Disappearing links and changed listings can require a new acknowledgement. Acknowledgement does not invent an applicable notice.
7. Query a live date for which the reviewed material really applies. Historical January 2024 notices do not establish a December 2026 result.

Live mode remaining **unknown** is the correct result when there is no applicable reviewed instruction. An earliest permitted start also does not establish an exact start time. Read [RESEARCH.md](RESEARCH.md) for the evidence and [OPERATIONS.md](OPERATIONS.md) for the review workflow.

The pilot accepts at most 5 MiB per downloaded document, 25 PDF pages, and 140,000 extracted characters. A separate **350,000-byte UTF-8 JSON record limit** applies to both local and DynamoDB storage. Text, page copies, metadata, and a draft share that record budget, so it can be reached before the character limit. Use short, independently scoped official notices; excessive evidence is rejected visibly, never silently truncated.

## 9. Enable regular checks and change notifications

Each source has its own `monitor_enabled` setting. Enable it only for sources that you have configured and tested. Then run `sam deploy --guided` from `infra/`, retain your existing parameter choices, and set `EnableSchedules=true`. Re-run the configuration and publication scripts afterward.

The source schedule checks opted-in sources; the notification schedule evaluates live subscriptions for **today and tomorrow in Asia/Kolkata**. Saving a new subscription immediately establishes a separate baseline for each date. Tomorrow's baseline survives midnight as that date becomes today; a newly added future date gets its own baseline. Later observed changes in the decision or its verification state create an in-app event. A genuine repeat transition, such as A → B → A → B across separate checks, can generate another event when B returns.

The schedule observes states at polling times and can miss intermediate changes between runs. Historical replay never feeds these subscriptions. Browser refresh while the app is open is separate from the server schedules; this release does not claim background browser push or SMS delivery.

### Optional email

The app works without email. To enable it:

1. Create and verify an email or domain identity in **SES in the stack's Region**. Use the [official SES setup guide](https://docs.aws.amazon.com/ses/latest/dg/getting-started-sending.html).
2. In the SES sandbox, verify the recipient email too. Cognito email verification and SES identity verification serve different purposes. Production access is a separate SES request; see [SES sandbox rules](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html).
3. Update the stack with `EmailFrom` set to the actual verified sender. When using a verified domain identity, set `SesIdentityArn` to its exact ARN. For an individually verified sender, leaving `SesIdentityArn` empty scopes the permission to that sender's email-identity ARN.
4. Re-run the post-deployment scripts. Sign in with a verified email and opt in on an individual subscription.
5. Observe a controlled change in a reviewed test/pilot source and inspect the notification record and SES result. A first subscription baseline is not a test email.

Only `NotificationFunction` receives `ses:SendEmail`. API requests and ingestion jobs do not directly send application emails. Each queued email belongs to the subscription instance that created it; unsubscribing and later subscribing again does not revive that old email. Delivery is recorded, and failed attempts remain inspectable; a crash after SES accepts a message can still cause a duplicate during retry. This is not an exactly-once delivery claim.

### Optional Bedrock drafts

Select a Converse-compatible text model available to your account and Region using the [official model documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html). This project does not hard-code an availability or pricing promise for a particular model.

For a directly invocable foundation model, set `BedrockModelId` to its exact ID and optionally set `BedrockRegion`. The template constructs the corresponding model ARN. For an inference-profile ID/ARN, also supply `BedrockInvokeResourceArns` as a comma-separated list containing the exact profile ARN and every backing foundation-model ARN required by that profile. The optional policy also permits `GetInferenceProfile` on the supplied resources. Consult [inference-profile prerequisites](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html).

The template also scopes an invocation grant to the selected Region's account default project, consistent with the current [Converse API permission reference](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html). It grants no wildcard access to all models and creates no model subscription or provisioned throughput. Model access, marketplace terms where applicable, account restrictions, and allowed destination Regions remain account-specific.

After deployment, **Extract draft** is a reviewer action that queues work. The browser polls the private job endpoint while the worker invokes the model. A draft is schema-checked and still requires human correction and approval. A failed or slow model call produces a job failure rather than an approved instruction; the manual JSON review path remains available. Model-invocation permissions belong to the worker, not the public API function.

## 10. Check the deployment before sharing it

Use `ApiUrl` from stack outputs:

```text
https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com/api/health
```

Verify these observable results:

- The HTTPS website loads its local assets and the real `config.js`; no S3 bucket has been made public.
- Public historical scenarios work and remain visibly historical.
- `/api/config` reports Cognito mode and does not expose a local admin token.
- A private endpoint without a token returns an authentication error. A signed-in non-reviewer cannot use reviewer actions.
- A current date with no approved applicable notice produces unknown, rather than a fabricated opening time.
- A source check produces a job and a document/error record; a document does not publish itself.
- With schedules enabled, CloudWatch shows runs and the source timestamps change only after real checks.
- If email or Bedrock is enabled, test those separately. A successful infrastructure deployment does not prove their account permissions or delivery behavior.

If an AWS function fails, use its log-group output with `aws logs tail`, or open the corresponding `/kal-subah/STACK_NAME/...` log group. For example, `aws logs tail /kal-subah/kal-subah/worker --since 30m --region ap-south-1` shows recent worker logs. See the troubleshooting table in [OPERATIONS.md](OPERATIONS.md).

## 11. Updating and removing a deployment

For an update, rebuild from `infra/`, deploy using the saved settings, and run both post-deployment scripts again. Review changes before applying them. Keep current source and reviewer settings consistent with the actual deployment.

To stop scheduled activity, update `EnableSchedules=false`. To remove the application infrastructure, run `sam delete --stack-name kal-subah --region ap-south-1` from `infra/` and review the deletion prompts. The template intentionally **retains the DynamoDB table, evidence bucket, website bucket, and Cognito user pool** to avoid silently destroying evidence and user records. Retained resources can continue to incur charges. Back up or explicitly delete them separately once you have decided what to keep; deleting current S3 objects alone does not remove version history.

The scripts and this guide do not automatically purge retained records or disable resources in your account.

## Stack outputs used by the scripts

| Output | Meaning |
| --- | --- |
| `ApiUrl` | API base origin, without `/api` appended |
| `WebsiteUrl` | CloudFront HTTPS origin, without trailing slash |
| `WebsiteBucketName` | Private destination for static files |
| `CloudFrontDistributionId` | Distribution to invalidate after publication |
| `CognitoUserPoolId` | Authentication user pool |
| `CognitoUserPoolClientId` | Public PKCE client ID |
| `CognitoHostedUiUrl` | Full `https://...amazoncognito.com` login origin |
| `CognitoRegion` | User-pool Region |
| `TableName`, `EvidenceBucketName` | Persistent application data |
| `JobQueueUrl`, `JobQueueArn`, `DeadLetterQueueUrl`, `DeadLetterQueueArn` | Queue operations and investigation |
| `ApiFunctionName`, `WorkerFunctionName`, `SourceScheduleFunctionName`, `NotificationFunctionName` | Deployed function identifiers |
| `ApiLogGroupName`, `WorkerLogGroupName`, `NotificationLogGroupName` | Log groups for `aws logs tail` or the CloudWatch console |

Additional official references: [CloudFront OAC](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html), [HTTP API JWT authorizers](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-jwt-authorizer.html), [SQS/Lambda visibility and retries](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html), and [DynamoDB transaction IAM](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis-iam.html).
