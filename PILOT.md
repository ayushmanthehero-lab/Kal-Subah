> **Mumbai + Vercel**  Start with [START_HERE.md](START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Kal Subah pilot

Run the local app with the included launcher. The live view needs a family profile or a named school and grade. Historical examples have their own tab. The Hindi control covers key prompts and verdicts. The original evidence stays in its source language.

## Cloud release

Use the SAM stack in infra and its deployment instructions. Supply an authorized Bedrock Converse model ID, region and permitted resource ARNs. Configure SES with verified identities. Use the stack's DynamoDB, S3, Cognito and scheduled worker. Allow the exact frontend origin in CORS and Cognito callbacks. For a separate Vercel frontend run python scripts/static_site.py https://YOUR-API ../site and deploy only the generated site directory. Keep AWS credentials off the frontend. The root Vercel Python entry rejects production with missing persistent configuration. Use the AWS worker for ingestion and delivery.

Run python scripts/cloud_check.py https://YOUR-API to check reported storage and one billable Bedrock response. This sends no personal data. Verify persistence by reading a reviewed test record after a cold start. With a consenting test mailbox, subscribe to a test school, establish a baseline, publish a revised test notice, run the scheduled check twice and confirm one received message with both instructions. Check the SES delivery event and inbox. Do not publish test notices to a real school.

## Parent study

Recruit 5 to 10 consenting adults. Use aliases only. Open study.html locally. Alternate the order of paper and app tasks. For paper use the January 7 school circular linked in the study. For the app open Historical replay, Two children, different mornings. Ask which child travels on January 8, 2024. Repeat with another pair of grades to reduce recall. Count a result only if both decisions are correct. Record mistakes separately. Report the median paired time difference, participant count and feedback with consent. No results have been collected.

## Adding schools

Use Reviewer desk to register a school and its official source. Verify the exact domain, class coverage, dates and exception wording against the original notice. Require human approval before publication. Check Sources & freshness and confirm stale and conflicting cases before inviting families.

The 44-second local walkthrough uses sample profiles, archived evidence and test scenarios. No AWS inference, email receipt or parent outcome is claimed.
