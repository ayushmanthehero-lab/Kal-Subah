# Kal Subah 1.6.1 | Connect the Vercel parent app to AWS

[Live app](https://kal-subah-winter.vercel.app/#today) · [Live configuration](https://kal-subah-winter.vercel.app/api/config) · [Vercel project](https://vercel.com/solo-0e97/kal-subah-winter) · [CloudFormation in Mumbai](https://ap-south-1.console.aws.amazon.com/cloudformation/home?region=ap-south-1)

## Start here

The public site already has the new AWS connection code. To turn it on, extract **Kal_Subah_Winter_161.zip** into a new folder. Open the inner **kal-subah** folder containing scripts, backend and Install_Windows.bat. Click the address bar in File Explorer, type powershell and press Enter. Run steps 1 through 4 below in order. Local installation is optional.

**Costs and privacy.** The deploy command creates billable resources, queues a first scan and starts hourly checks. Review [AWS pricing](https://aws.amazon.com/pricing/) and set a spending alert in [AWS Budgets](https://console.aws.amazon.com/billing/home#/budgets) first. Alerts do not stop charges. The default daily allowances across all visitors are 20 question requests, 8 document requests and 30 OCR pages, resetting at midnight in India. Failed calls can consume an allowance. These are usage limits, not a rupee or dollar cap. Lambda time, logs, storage, SQS, DynamoDB and Vercel usage are separate.

This deployment uses **global.amazon.ergo-1.0** from Mumbai. Bedrock may process input outside India. Use fictional nicknames and public documents. The server removes known profile aliases and screens common private strings before sending a question for interpretation. Free text can still contain personal information. Avoid full names, addresses, IDs, phone numbers and secrets. Family profiles and timetable entries go to Vercel for checks. The AWS question function receives only the screened question. No family database, public Lambda URL or AWS access keys are required.

## 1. Verify the computer and AWS account

Install [64-bit Python 3.12 or 3.13](https://www.python.org/downloads/windows/) with the launcher, plus [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Reopen PowerShell after installation. Replace py with python if that is your installed Python 3 command. The deployment script uses the standard library and pip. No Docker, SAM, Node.js or local web server is needed to connect the existing site.

~~~powershell
py --version
py -m pip --version
aws --version
aws sts get-caller-identity --profile kal-subah --region ap-south-1
~~~

Check the returned AWS account and developer identity. If the browser login expired, run the following and select your dedicated developer session. Keep passwords, tokens and keys out of chat, Vercel and Git.

~~~powershell
aws login --profile kal-subah --region ap-south-1
aws sts get-caller-identity --profile kal-subah --region ap-south-1
~~~

A successful identity check verifies sign-in only. Your current SES or Bedrock permissions alone cannot create the infrastructure. Use an authorized deployment user or role. The script refuses root. You can substitute a different authorized CLI profile by adding --profile PROFILE_NAME to every Python command that contacts AWS.

The deployment identity needs permission to manage the two CloudFormation stacks and their change sets, create and configure private S3 buckets and upload packages, manage the Lambda functions, event source mapping, EventBridge rule and target, SQS queues and policy, DynamoDB table and TTL, CloudWatch logs and alarm, and create or reuse the IAM OIDC provider. It also needs to create and manage the three IAM roles and policies, attach the Lambda logging policy, and pass the two execution roles to Lambda. The checks need Lambda InvokeFunction, SQS SendMessage and GetQueueAttributes. A trusted AWS administrator can run the deployment once using an authorized profile. Keep these deployment permissions separate from the Vercel runtime role.

In [Bedrock in Mumbai](https://ap-south-1.console.aws.amazon.com/bedrock/home?region=ap-south-1), verify Amazon Ergo 1.0 and global inference are allowed by the account and organization. The script creates the Lambda permissions. A successful paid probe in step 3 is the end-to-end model check. SES production access is unrelated to school checks.

## 2. Build and deploy the AWS services

The following command only renders the CloudFormation files for inspection. It makes no AWS changes.

~~~powershell
py .\scripts\deploy_aws.py --render
~~~

Review aws-build\assets.json and aws-build\pipeline.json. The rendered pipeline uses placeholder package locations. The deploy command supplies the correct S3 location automatically. Optional build-only test, with internet access to PyPI and no AWS charges, is **py .\scripts\deploy_aws.py --build**.

When you are ready to incur AWS usage, run this once.

~~~powershell
py .\scripts\deploy_aws.py --deploy
~~~

This packages Linux Python 3.12 x86-64 dependencies, creates **kal-subah-build** and **kal-subah-vercel** in ap-south-1, prints two Vercel values, invokes the status check and queues a scan. Wait for the command to finish. Save the printed KS_AWS_ROLE_ARN and KS_AWS_QUERY_FUNCTION values. You can see them again with --check. Do not deploy the older infra/template.yaml alongside this setup. That template is for a separate AWS-hosted application.

| Component | What this stack sets up |
| --- | --- |
| EventBridge and SQS | An hourly cycle, one task per registered source, delayed OCR polls, retries, a dead-letter queue and a CloudWatch alarm. No email subscription is created. |
| Worker Lambda | Checks registered HTTPS domains and public listing pages, follows relevant links and extracts HTML, PDF text, dates and class information. It runs outside a customer VPC so it can access public sites. |
| Private S3 | Stores original PDFs and images, cached AI and OCR results, and per-school feeds. Objects in the feed bucket expire after 30 days. The separate package bucket keeps deployment archives for rollback. |
| Amazon Textract | Asynchronously reads supported scanned PDF, JPEG and PNG files. Results appear on a subsequent scan. Partial or unclear scans do not authorize attendance. |
| Amazon Bedrock | Ergo identifies class and date information in eligible documents and interprets short parent questions. The app checks evidence and applies timetable rules. The model cannot publish instructions. |
| DynamoDB | Atomically counts daily question requests, document attempts and OCR pages. Old counters expire. |
| Private query Lambda | Reads school summaries, reports configuration and interprets questions. The Vercel role can invoke only this function. |
| IAM and CloudWatch | The team OIDC provider, production-only trust, separate execution roles, 14-day Lambda logs and a failed-jobs alarm. |

To choose smaller initial limits, use the following **instead of** the first --deploy command. Setting a category to 0 disables it. These flags replace the defaults for that deployment. Repeat your custom limits on future deployments. The first deployment can also use --no-first-scan to wait for the hourly trigger.

~~~powershell
py .\scripts\deploy_aws.py --deploy --questions 5 --documents 3 --pages 5
~~~

## 3. Check AWS before connecting Vercel

~~~powershell
py .\scripts\deploy_aws.py --check
~~~

Look for monitor true, the model ID, your daily limits and a timestamp for each source. Waiting is expected during the first scan. Run --check again after several minutes. A partial scan lists issues. The worker can read at most 24 items per school scan, with separate limits of 8 MiB and 40 pages per PDF. Unsupported layouts, broken links and private material reduce coverage. A completed scan alone cannot guarantee attendance.

Run the next command once for a real billable Ergo test. It uses one question allocation. Look for state ok. To verify Textract, look for OCR counts in --check and ocr_complete in the worker log after the collector encounters a scan. A count of zero can mean all documents had usable text or a job is still pending.

~~~powershell
py .\scripts\deploy_aws.py --test-bedrock
~~~

The --scan command queues another complete collection. It can incur charges. Use it once if you want to pick up completed OCR sooner. Otherwise wait for the next hourly scan.

## 4. Connect the existing Vercel site

1. Open [kal-subah-winter](https://vercel.com/solo-0e97/kal-subah-winter). Confirm the team slug is **solo-0e97** and the project name is **kal-subah-winter**.
2. In Project Settings, find **OpenID Connect (OIDC)** under Security. Use the **Team** issuer with the default audience. If a provider already exists, the installer checks for the correct audience and reuses it. The exact values are below.
3. Open **Settings → Environment Variables**. Add both values from --check to **Production** only. Paste the values after each equals sign, without quotes. Do not add AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, a bearer token, a local AWS profile or a manually copied OIDC token.
4. Open **Deployments**, find the production deployment containing the new AWS connection, click **… → Redeploy** and wait for Ready. Refresh the production URL. Preview deployments deliberately lack access.

| Setting | Required value |
| --- | --- |
| KS_AWS_ROLE_ARN | Output VercelRole, beginning with arn:aws:iam:: and containing role/ |
| KS_AWS_QUERY_FUNCTION | Output QueryFunction, the Lambda function name |
| Team issuer | https://oidc.vercel.com/solo-0e97 |
| Audience | https://vercel.com/solo-0e97 |
| Subject | owner:solo-0e97:project:kal-subah-winter:environment:production |

Run this in PowerShell to verify the production link.

~~~powershell
$site = "https://kal-subah-winter.vercel.app"
(Invoke-RestMethod "$site/api/config").features | Select-Object aws_pipeline,bedrock,bedrock_model,auto_ergo,ocr,scheduled_checks
Invoke-RestMethod "$site/api/health"
~~~

With the default limits, the expected result is **aws_pipeline = connected**, bedrock, auto_ergo, ocr and scheduled_checks true, and health ok. These flags confirm the query connection and enabled configuration. Use step 3 to confirm real processing. The separate admin draft flag auto_draft stays false by design. The public build does not expose the reviewer, staff API or automatic publication.

Check the live feed with a synthetic request, without sending a name or invoking the question model.

~~~powershell
$day = [TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, "India Standard Time").AddDays(1).ToString("yyyy-MM-dd")
$body = @{ requests = @(@{ school_id = "mams-delhi"; grade = 4; mode = "live"; activity = "regular"; date = $day }) } | ConvertTo-Json -Depth 5
(Invoke-RestMethod "$site/api/public-updates" -Method Post -ContentType "application/json" -Body $body).updates | Select-Object name,status,at,documents,ocr,ergo,issues
~~~


## Run the parent flow

Enter “Aru is in Class 4 and Ani is in Class 9. Both go to MAMS.” Choose **Fill details → Save & check notices**. Expand **School notices** and check the timestamp, issue list and original links. Ask “Does Aru have school tomorrow?” and “Are exams still happening if regular classes are suspended?” Check the answer label to see whether Ergo interpreted the question.

Public checks cover MAMS, DPS RK Puram, DPS East of Kailash, DPS Vasant Vihar, DPS Mathura Road, Modern School Barakhamba and relevant Delhi Directorate of Education pages. DPS RK Puram junior profiles need the correct junior campus. Private portals and WhatsApp are excluded. New campuses require a verified directory entry. The generic crawler discovers public notice, calendar and timetable links within the registered domains. Password screens, unsupported layouts and restricted resources can still prevent collection.

Before AWS is connected, Vercel uses bounded on-demand checks of up to six public pages or text PDFs per campus, plus a separate MAMS listing check of up to three recent PDFs. That fallback uses temporary storage. The page must be open for browser alerts. With AWS connected, scheduled collection continues even when the laptop is off. The app discards dated decisions from AWS feeds more than two hours old. It keeps timetable and calendar planning separate from school confirmation. No email or mobile push delivery service is provisioned.

## Use a class timetable and school calendar

1. On Home or My Children, choose **Add timetable & calendar** for a child. Check the term dates. The form suggests an April to March school year.
2. Select the regular school days and optional hours, or paste text copied from the timetable and select **Fill from text**. A supported example is “Monday to Friday 7:50 am to 2:05 pm”. Enter one holiday or break per line with full dates, such as “Holiday 25 December 2026”. Use the actual details for this class.
3. Add dated holidays, special school days, online classes and exams. An .ics file can fill simple, non-repeating all-day events. Review the class, dates and skipped rows before saving. Use the manual fields for images or unsupported formats.
4. Choose **Save timetable** and ask “Does Class 4 at MAMS have school tomorrow?” or “When is the next school day?”. Open **How this was worked out** on a card to see the evidence.

The schedule stays with the child in this browser. Changing the school or class clears it. Structured dates, day numbers, hours and event types travel with checks. Files and pasted schedule text stay on the device. A scheduled day is a planning estimate. Only reviewed, current school instructions can confirm attendance. Check separately for exam exceptions and late notices.

## Install on Windows

Extract the full source ZIP into a fresh folder. Close earlier previews with Ctrl+C. Open the inner kal-subah folder. Install [64-bit Python 3.12](https://www.python.org/downloads/windows/) with pip and the launcher. For scans enable English OCR in Windows language settings.

Double-click Install_Windows.bat. It creates .venv, installs dependencies and runs the no-charge launcher. On later starts double-click Start_Checked_Parents.bat. Use the address printed in the terminal, usually http://127.0.0.1:8765. Keep the console and Home page open. The first scan establishes a baseline. Browser alerts cover new checked notices for saved classes. Use the same port and browser for saved profiles.

Manual installation from PowerShell in the project folder works as follows.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows.txt
.\Start_Checked_Parents.bat
~~~

## Optional Amazon Bedrock on Windows

Skip this section for the public Vercel app. Model calls cost money and global inference can process data outside India.

1. Use your existing kal-subah developer profile with the latest [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). Keep root credentials out of this application. For a new profile see [AWS developer sign-in](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html).
2. In PowerShell run these commands from the extracted project. If your login has expired, use aws login --profile kal-subah and repeat the identity check.

~~~powershell
$env:AWS_PROFILE="kal-subah"
$env:AWS_REGION="ap-south-1"
$env:BEDROCK_REGION="ap-south-1"
$env:BEDROCK_MODEL_ID="global.amazon.ergo-1.0"
aws sts get-caller-identity
~~~

3. In Amazon Bedrock select Mumbai and check the Amazon Ergo-1.0 model card. The developer identity needs bedrock:InvokeModel for the global inference profile and its permitted underlying model resources. The identity check alone does not validate model access. See [AWS profile permissions](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-prereq.html) and [Ergo availability](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html).
4. If your existing .env is intentionally configured for Ergo, double-click Start_Automatic_Ergo.bat. The launcher checks this folder and the earlier G-drive installation for .env. For CLI profile authentication without a legacy bearer token run the following in the same PowerShell session instead.

~~~powershell
.\.venv\Scripts\python.exe -c "import os,subprocess,sys; os.environ['AWS_BEARER_TOKEN_BEDROCK']='';sys.exit(subprocess.call([sys.executable,'scripts/parent_preview.py','--ergo','--collect','--schools','--review-ergo','--port','8765']))"
~~~

The automatic launcher can make up to eight document requests shared across schools per launch. Restarting resets the budget. Some questions can make up to two further calls per question. Start_Ergo_Parents.bat leaves automatic review off. Check the document request counter in School notices and verify actual charges in AWS. Keep secrets out of Git, Vercel, chat and the demo recording.

## Vercel source redeployment or recovery

You only need **Kal_Subah_Vercel_161.zip** when deploying the application code again. Extract it and open the inner **kal-subah-vercel** folder with app.py, requirements.txt and vercel.json. Use [Node.js LTS](https://nodejs.org/). In PowerShell run these commands, selecting team solo-0e97 and the existing kal-subah-winter project during linking.

~~~powershell
npx.cmd vercel@latest login
npx.cmd vercel@latest link
npx.cmd vercel@latest deploy --prod
~~~

Use the FastAPI preset and leave build and output overrides blank. For Git deployment, use only the generated site folder as the project root. To regenerate it from the full project after editing, run **py .\scripts\build_judge.py ..\kal-subah-site-new** with a new output folder. Never deploy the full archive, AWS package, .env, .aws, .venv, databases or runtime logs to Vercel. A different Vercel team or project requires updating TEAM and PROJECT in scripts/aws_infra.py and deploying the matching IAM trust policy. Keep the production-only subject restriction.

## Pause, troubleshoot and remove

To stop scheduled collection, disable the work queue consumer and set the query and extraction allowances to zero, run this in the full project folder.

~~~powershell
py .\scripts\deploy_aws.py --pause
py .\scripts\deploy_aws.py --check
~~~

Allow in-flight jobs to finish. Pausing keeps the stacks, storage and logs, which can still incur costs. Removing the Vercel variables alone leaves scheduled jobs running. To resume, run --deploy again with your chosen limits.

| Symptom | Check |
| --- | --- |
| AWS CLI login or token error | Use the developer profile from step 1. Confirm the system clock and internet access. Do not select the root session. |
| Cannot resolve pypi.org or failed to build | Check DNS, proxy and internet access, then run py -m pip install --upgrade pip and retry --build. Keep TLS verification enabled. |
| AccessDenied or stack rollback | Open CloudFormation → stack → Events and find the first failed resource. Have the authorized deployer address the named missing permission or organizational policy. A new stack in ROLLBACK_COMPLETE must be reviewed and removed before retrying. |
| Existing OIDC provider | Check IAM → Identity providers for the exact team issuer and audience. The installer detects and reuses that provider. Use --existing-provider only on the initial deploy if you verified the exact provider yourself. Never delete a shared provider. |
| aws_pipeline is not_configured | Add both Production environment variables, then redeploy. Setting only BEDROCK_MODEL_ID cannot connect this entry point. |
| aws_pipeline is unavailable | Verify issuer, audience, team, project name, subject, role ARN and query function. Check Vercel runtime logs and the Lambda Query log. Try --check. Check again after a minute to allow cached status to expire. |
| Connected but Ergo unavailable | Run --test-bedrock once, inspect the daily counts, then check Query and Worker logs for error types. Confirm the account allows the global profile and its destination Regions. The app falls back to school records on errors. |
| Stale, failed or partial feed | Check --check, the Worker log and the SQS failed queue. Look for 404s, layout changes, OCR limits, oversized files and blocked domains. Do not treat missing evidence as a school opening or closure. |
| A completed OCR job is missing from the app | The next school scan reads completed OCR text. Only checked excerpts are eligible for display. Verify dates and classes in the original scan. |

For permanent removal, pause first, then remove the two Production variables and redeploy Vercel. In CloudFormation review the resources and outputs of both stacks. Back up any school evidence you need. Empty **only** the two private S3 buckets listed under FeedBucket and Bucket for these stacks if you intend to delete that content. Delete kal-subah-vercel first, followed by kal-subah-build. Check for an OIDC provider used elsewhere before removing a stack-owned provider. Verify deletion and check AWS Billing for remaining resources.

## Verification and references

The code was tested with local school documents, simulated AWS services and phone and desktop browser sizes. The public site health and disabled-until-connected state were checked on Vercel. This build environment could not reach AWS sign-in or the Python package index for the Linux Lambda build. The AWS stacks, real Ergo and Textract calls, and AWS-to-Vercel permissions need the live checks above. No production attendance data was published.

[AWS CLI login](https://docs.aws.amazon.com/cli/latest/reference/login/) · [CloudFormation deploy](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/deploy.html) · [Ergo model and Regions](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html) · [Global inference permissions](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html) · [Textract asynchronous processing](https://docs.aws.amazon.com/textract/latest/dg/async.html) · [Vercel and AWS OIDC](https://vercel.com/docs/oidc/aws) · [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi)



