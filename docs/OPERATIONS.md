> **Mumbai + Vercel**  Start with [START_HERE.md](../START_HERE.md) or open Kal_Subah_Setup.html. The older CloudFront workflow uses different login URLs. Follow one deployment path.

# Kal Subah — operating and reviewing the pilot

This runbook describes the source-review workflow, authentication boundaries, failure handling, and limits of the supplied implementation. Deployment instructions are in [AWS_SETUP.md](AWS_SETUP.md); primary research is in [RESEARCH.md](RESEARCH.md).

The application's working promise is bounded: **it explains the reviewed instructions applicable to one school, class, date, and activity, and exposes uncertainty when the evidence is insufficient.** It is not an official source of school directions and does not claim complete internet coverage.

## 1. Decision states and what to do with them

| State | Meaning | Appropriate next step |
| --- | --- | --- |
| `confirmed` | Applicable reviewed evidence is compatible and the monitored coverage meets the freshness checks. | Read the displayed scope, dates, and evidence; do not infer fields that remain unset. |
| `needs_confirmation` | A relevant instruction, relationship, or pending review prevents a complete answer. | Resolve the reason with the school or reviewer. |
| `unknown` | No applicable approved instruction establishes the answer. | Obtain an official instruction; do not assume school is open or closed. |
| `stale` | The evidence or monitored sources have not been verified recently enough. | Recheck sources and review changes before treating the result as current. |
| `conflict` | Applicable instructions cannot be combined consistently. | Inspect the cited passages and obtain a clarified or replacement instruction. |

`earliest_start` is a lower bound, not an exact `start_time`. A prohibition on physical classes does not automatically establish an online timetable. Regular classes and exams are separate activities. Absence of an exam cancellation does not prove that an exam is scheduled.

The decision contains its applicable and excluded notices, reasons, check time, last verified time, source coverage, and a semantic fingerprint. The fingerprint detects a meaningful change; it is not a cryptographic attestation by the school or authority.

## 2. Source onboarding

Only a reviewer can register or modify a monitored source. Keep a separate source identity for each issuing authority or school. Do not repurpose an issuer that already has approved notices as a different school, district, or authority.

Choose an official notice-listing URL, exact allowed hosts, a bounded document-link pattern, and the school's/jurisdiction's scope. The first release deliberately watches an explicit registry. School choices are read from the API's registered schools; there is no claim of automatic discovery of every Indian school.

To onboard a school through the authenticated reviewer API, first call `PUT /api/admin/schools/example-school` with this request shape, substituting the actual verified details:

```json
{
  "expected_version": 0,
  "school": {
    "name": "Example School",
    "district": "Verified district",
    "state": "Verified state",
    "source_ids": [],
    "timezone": "Asia/Kolkata"
  }
}
```

Next register its source through `PUT /api/admin/sources/{source_id}`, setting `school_id` to the new school ID for a school source. Finally update the school with the current returned `expected_version` and the appropriate `source_ids`. This school-then-source-then-link order avoids a circular first-registration requirement. Linked sources must share the school's district and state, and a school source cannot be linked to a different school. Geography on an existing school is immutable; register a new ID if the underlying school or geography changes. A new record uses version zero; subsequent changes use the version returned by the API.

Configure `max_age_minutes` according to the operating schedule and staffing you can actually maintain. A source registration resets health to unconfigured and requires a real check. The API does not accept a client-supplied timestamp as proof that a source was checked.

Source checking follows this sequence:

1. Fetch the configured listing with HTTPS, host, DNS/IP, redirect, download-size, and time limits.
2. Match a bounded set of links and attempt the full configured check. A partial or failed check must not advance successful-coverage time as though the source had been fully verified.
3. Store a fetched document under a content-derived identifier, with the original URL, byte hash, observed time, and raw evidence location.
4. Flag new/changed material for review. Missing links do not constitute withdrawal instructions.
5. Require an explicit coverage acknowledgement after initial discovery or relevant listing changes.

Use `POST /api/admin/sources/{id}/acknowledge` with the current source version and a meaningful review note only after reviewing the listing's scope. An acknowledgement clears a coverage-review requirement; it does not approve documents and does not make an absent instruction exist.

Automatic polling requires both `EnableSchedules=true` in the stack and `monitor_enabled=true` on the particular source. The first deployment disables schedules. A manual check remains available to a reviewer.

## 3. Document review and publication

The reviewer must inspect the original source and the extracted text. For a scanned PDF, AWS queues an asynchronous Textract operation and polls for its result; local mode can request a checked manual transcription. OCR that fails, is incomplete, or exceeds limits remains unresolved. The worker never approves a notice.

The collected-original download uses `GET /api/admin/documents/{doc_id}/original` and requires reviewer authentication. Local mode returns the stored file. AWS returns a signed private-S3 download URL with a 60-second expiry; the browser opens that URL as a download. Obtain a fresh link if it expires, and treat it as a temporary bearer link rather than a public evidence URL. This keeps the source bytes available for review without sending a large binary response through API Gateway.

A reviewer may request a Bedrock draft if a model has been configured. In AWS this creates a job; the frontend polls its status. Raw page/document text is untrusted input to extraction, and no instructions found inside it authorize tool calls or publication. The deterministic resolver, rather than the model, makes the final decision from approved structured rules.

Before approving, check the following details against the original:

- Correct issuer, reference, school/jurisdiction, and document identity.
- Issue time, the actual observed time, and effective dates, without backdating the live collection record.
- Explicit grades and activities for every instruction.
- Whether a time is exact, a minimum, or a maximum.
- Whether online teaching is required, optional, scheduled, or still to be confirmed.
- Exact supporting passages and the correct page for each rule or relationship.
- Any withdrawal or replacement target, its issuing source, and the rule-level scope of the change.

Approval requires the document's current `expected_version`. If another reviewer or worker has changed the record, reload it and review the new content; do not silently resend an old approval with an updated version number.

Approved notice content is immutable through the review flow. The application supports a separate interpretation-correction workflow, preserving the earlier notice and original bytes. Rejecting an unreviewed document means it should not publish; it is not a withdrawal of an already approved instruction.

If the bytes at an existing source URL change, the newly collected document has a new hash and record. Earlier evidence is marked as replaced, and decisions relying on it lose current-integrity status until the change is reviewed.

### Correcting a reviewed interpretation

Use this workflow when the application misread the same collected original, such as assigning the wrong grade range or treating a minimum time as an exact time. An issuing authority's later withdrawal or replacement is a different event: collect and review that new official document with its explicit supported relationship.

1. Download and inspect the active collected original. Confirm that the mistake is in the application's interpretation rather than a change to the source bytes.
2. Call `POST /api/admin/documents/{doc_id}/reopen` with the document's current `expected_version` and a `review_note` explaining the mistake. The note must contain 10–2,000 characters. The endpoint requires reviewer authorization.
3. Reopening creates `INTERPRETATION_RETRACTION` metadata for the previous approved interpretation and an audit event. Its immutable `NOTICE` record and original source bytes remain stored. The affected interpretation stops being eligible as an approved answer, the source becomes pending review, and the document returns to `pending` or `needs_ocr` if checked text is unavailable.
4. Correct the candidate and evidence against the original, using a new notice ID. An existing candidate receives a new ID when reopened. Preserve the document's actual issue date and observed time; the correction is not a newly issued school order.
5. Approve through the ordinary version-checked approval endpoint using the newly returned document version. This creates a new `NOTICE`; it does not overwrite the earlier interpretation. Recheck the live decision and any related notices after approval. In particular, review dependent withdrawal/replacement documents when their target interpretation changes; correcting an interpretation must not reinstate an instruction that its issuer retired.

An active rejected document can also be reopened if that rejection was mistaken. A retired document with changed/replaced source bytes cannot be reopened; review the newly collected bytes instead. Do not invent an issuer-withdrawal relationship to represent an application review correction.

An existing full-document withdrawal follows the corrected interpretation of the same active original only when its publisher identity remains unchanged. A partial relationship also requires each referenced rule's meaning to remain unchanged. Otherwise the dependent record is flagged for review in the reviewer document list and cannot confirm attendance; reopen that dependent interpretation and reconcile its target and evidence. The stored original relationship is never rewritten silently. A different collected file with the same issuer, publisher reference and IST issue date cannot be approved as a fresh order: keep ambiguous duplicates or reappearances pending until the issuer's publication identity and existing withdrawals are reconciled.

## 4. Storage layout and limits

AWS uses one DynamoDB table with string keys `pk` and `sk`. `pk` is the record kind, `sk` is its identifier, `payload` is an encoded JSON **string**, and `version` is a number. The JSON-string payload is intentional: it preserves consistent JSON values between SQLite and DynamoDB adapters. No business decision depends on DynamoDB TTL deletion.

Examples of record kinds include `SCHOOL`, `SOURCE`, `DOCUMENT`, `NOTICE`, `INTERPRETATION_RETRACTION`, `JOB`, `AUDIT`, `SUBSCRIPTION`, `OUTBOX`, and `NOTIFICATION#<owner-sub>`. Queries use the partition key and paginate DynamoDB responses. The application then enforces a finite pilot collection limit rather than silently returning the first page.

| Limit | Current behavior |
| --- | --- |
| Downloaded evidence | At most **5 MiB** per document. |
| PDF size by pages | At most **25 pages**. |
| Extracted/reviewer text | At most **140,000 characters**. Excess content must be handled explicitly. |
| Serialized record | At most **350,000 UTF-8 bytes** of encoded JSON, excluding the separate version attribute; enforced consistently in SQLite and DynamoDB. |
| API request body | At most **300,000 bytes**, including JSON syntax and all submitted fields. |
| Individual fetch | Bounded to approximately **20 seconds** by the fetcher's limits. |
| Matched links per source check | At most **10**. Broader listings require a narrower reviewed scope. |
| Source-check work budget | **225 seconds**, inside a **300-second** worker invocation. |
| Collection reads | At most **1,000 records per kind** in the pilot; exceeding it fails visibly. |
| Comparisons | At most **6** requests per call. |
| Account subscriptions | At most **20**. |
| SQS worker | Batch size **1**, at most **2 concurrent** queue-triggered invocations. |
| Job visibility timeout | **1,800 seconds**, six times the worker timeout. |
| Job delivery limit before dead-lettering | **5 receives total**, including the initial receive; not five additional retries. |
| Queue retention | Main queue **4 days**, dead-letter queue **14 days**. |
| Log retention | Default **14 days**, configurable in the stack. |

These are pilot bounds, not a scale benchmark. The text, page-level text, metadata, and draft stored on one document all count toward its serialized-record budget. Non-ASCII text can use several UTF-8 bytes per character, and repeated page text adds bytes. The record limit can therefore be reached before the document-character limit; typical pilot originals should be much shorter. The application fails visibly rather than truncating instructions to fit. Review an independently scoped official notice or extend the storage design deliberately before processing larger material.

Plan retention, partitioning, archival, and narrower queries before expanding beyond the collection bounds. In particular, job/audit/notification collections accumulate over time. There is no automatic deletion of approved evidence to keep below a limit.

Evidence is stored under `evidence/<source-id>/<content-hash>...` in a private, versioned S3 bucket. The table has point-in-time recovery. These facilities support recovery, but they do not make approved content legally immutable or replace an archival policy. See [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html) and [S3 versioning](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Versioning.html).

### Queue retries and job records

A `JOB` record stores the latest application status and error. The current implementation does not persist an SQS receive-attempt counter on that record. A failed attempt sets `status=failed` and returns the item as a partial batch failure; SQS can still deliver it again. Read the queue's receive count and dead-letter state to distinguish a recent failed attempt from exhausted delivery. The configured `maxReceiveCount` is five total receives, including the first delivery. A job already marked completed skips its action when that same ID is delivered again.

Do not manually submit a duplicate action merely because a job shows failed: inspect the active queue and worker logs first. Failures before queue acceptance are recorded separately with a queue-delivery error. A process can fail between performing work and recording completion, so retries still require idempotent actions and reviewer checks; the job record is not an exactly-once execution guarantee.

OCR polling has a separate counter on the document: after 20 observed `IN_PROGRESS` responses it returns to `needs_ocr` for reviewer handling. Each delayed poll is a queue job, and transport/service failures can add SQS retries to those polls. Its polling window is therefore approximate, not a promise of completion after a fixed elapsed time.

## 5. Notifications

The browser can refresh live decisions while the page is open and display changes. Saved child aliases remain in browser storage; the application does not require a child's full name. This is separate from authenticated server subscriptions.

The scheduled notification function evaluates **today and tomorrow in Asia/Kolkata**, keeping a separate baseline for each date. Saving a new subscription establishes both baselines immediately. Tomorrow's baseline survives midnight and becomes today's baseline; a newly introduced future date gets its own initial baseline without a fabricated change event. Later observed semantic changes produce owner-scoped in-app notifications. Historical replay never drives this process.

Each date has a transition sequence, and each newly created subscription has a distinct instance identifier. Event identity includes those values, so a real A → B → A → B sequence observed across separate checks can produce a second event for the return to B. Versioned transactions prevent concurrent runs from recording the same transition twice. Scheduled polling observes snapshots and can miss intermediate changes between runs; it is not a complete event stream of every source edit.

Optional email requires a configured SES sender, an opted-in subscription, and the signed-in user's verified Cognito email. The public API does not accept an arbitrary destination address as a subscription recipient. Before sending queued mail, the notifier checks whether the same subscription instance still exists, is opted in, and still has the same destination. Unsubscribing and later creating the same school/class subscription makes a new instance, so an old outbox entry cannot become eligible again merely because those choices match.

The outbox uses versioned claims and a lease to reduce concurrent sends. It provides at-least-once delivery attempts: a process can crash after SES accepts a message but before the sent marker is stored. A retry can then duplicate the email. Every email includes its stable event identifier. A successful SES API result does not prove that the receiving mail server placed the email in the inbox.

The notifier records `pending`, `sending`, `sent`, `cancelled`, and terminal `failed` states. It persists an attempt count before sending and marks a caught send failure terminal when that count reaches five. Crashes after claiming or sending can still lead to lease recovery and further attempts, so this counter is not a strict total-send guarantee. Failed application sends are not necessarily Lambda invocation errors because the notifier handles them. Inspect `OUTBOX` records as well as CloudWatch. In the SES sandbox, both sender and recipient identities must meet SES verification requirements; Cognito verification alone is insufficient. See [SES sending restrictions](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html).

## 6. Authentication and IAM boundaries

The CloudFront site contains no AWS access keys, Cognito client secret, or local admin credential. Its runtime config contains public endpoint/client identifiers. Login uses code + PKCE and the configured callback origin.

API Gateway requires a valid Cognito JWT and scope for the `/api/admin/{proxy+}` and `/api/me/{proxy+}` routes. The backend independently verifies access-token signature, issuer, client binding, expiry, and token type. Reviewer routes also require the `reviewers` group; personal subscriptions are keyed by the authenticated subject. A normal account cannot select another owner by adding a request field.

Local reviewer access is available only for the loopback development runtime. Lambda detection disables local privileges even if a local-auth environment value is accidentally supplied.

The AWS roles have different responsibilities:

| Role | Allowed work |
| --- | --- |
| API | Table reads/versioned writes, subscription deletion, evidence-prefix access, and enqueueing jobs. No model invocation or application-email permission. |
| Worker | Table reads/versioned writes, evidence-prefix reads/writes, consumption/re-enqueueing of its own queue, asynchronous Textract text detection, and optional explicitly scoped model inference. |
| Source scheduler | Table reads/versioned puts and enqueueing source-check jobs. |
| Notifier | Table reads/versioned puts and, only when configured, SES sending from the exact configured sender/identity. |

DynamoDB transactions are authorized using the underlying item actions such as `PutItem`, not a separate `dynamodb:TransactWriteItems` IAM action; see the [official transaction IAM guide](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis-iam.html). Textract's two asynchronous text-detection actions require `Resource: "*"` because those actions have no supported resource-level ARN; the policy limits the actions and requested Region, and S3 access is separately scoped. See the [Textract service authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_textract.html).

The private website origin permits CloudFront signed reads for only this distribution. API CORS permits the deployed site origin. CORS is a browser rule, not an authentication mechanism: public decision routes remain public, and private routes depend on tokens and backend checks.

## 7. Investigating failures

| Symptom | Check | Resolution |
| --- | --- | --- |
| Website returns `AccessDenied` immediately after deployment | Has the publishing script uploaded `index.html` and assets? Is CloudFront deployment complete? | Publish, wait for the distribution, and inspect the scoped bucket policy/OAC. Do not make the S3 bucket public. |
| Sign-in reports a callback mismatch | Does Cognito allow the exact HTTPS website URL ending in `/`? | Re-run `aws_configure.py`, publish config, and sign in from the deployed origin. |
| API call is blocked by CORS | Is the page running from the stack's CloudFront origin? | Use that origin and its matching API. Local mode uses the local server. |
| Signed-in reviewer receives 403 | Is the user in `reviewers`, and was the access token issued after the membership change? | Add the correct account if authorized; sign out and in. |
| Live result stays unknown | Are current, applicable, approved notices present? Has bounded source coverage been reviewed? | Complete the evidence review. Historical fixtures do not establish live status. |
| Source is stale/error | Last successful time, listing availability, allowed hosts, link pattern, job record. | Repair the fetch/configuration; recheck and review changes. Do not edit freshness timestamps directly. |
| PDF is `needs_ocr` | Scan quality, cloud Textract job state, text/page limits. | Inspect the original and submit a checked transcription, or resolve the OCR error. |
| Draft job fails | Model/Region access, exact model/profile IAM ARNs, model support for Converse, worker logs. | Correct configuration or use manual JSON review. Do not bypass evidence validation. |
| Reviewer save returns a version conflict | A worker or another reviewer changed the record. | Reload and review the current version. |
| DLQ alarm fires | The failed job body/ID and worker log group. | Diagnose first; retry/redrive only after the failure is fixed and the operation remains relevant. |
| Notification is visible but no email arrives | Email opt-in, verified address, sender identity/Region, SES sandbox, `OUTBOX` state, provider response. | Correct the specific delivery issue; retain the in-app result and avoid claiming inbox delivery from a send attempt alone. |
| Collection limit error | Record count for the named kind. | Archive/migrate or implement paginated/narrower business reads before growth. Do not silently truncate notices. |
| Record too large | UTF-8 size of the complete JSON record, including page text and draft. | Retain the original, review a shorter independently scoped notice, or extend the storage design. Do not cut off instructions to fit. |

Logs use `/kal-subah/<stack-name>/api`, `/worker`, `/source-schedule`, `/notifications`, and `/http-access`. API access logs omit authorization headers, bodies, and user identifiers. Operational access to DynamoDB/evidence remains an AWS administrator responsibility.

The supplied alarms cover dead-letter queue messages, queue age above 15 minutes, and invocation errors in all four functions. An alarm has a notification destination only if `AlarmTopicArn` was supplied. Item-level SQS failures can be returned normally by Lambda, so the dead-letter/age alarms are essential alongside the worker error alarm. A healthy invocation does not prove current source coverage.

## 8. Recovery, updates, and evidence retention

Before updating, preserve the deployed configuration, inspect the CloudFormation changes, and keep a backup of the source registry and any data you need to recover. Rebuild the backend, deploy, and reapply the Cognito URL/static-config scripts. Do not restore an old frontend config pointing to another stack.

If an approved interpretation was wrong, use the reopen-and-correct workflow in section 3. If the issuer changes its instruction, collect and review the new official document. Rolling back the application's code does not correct either situation and should not silently rewrite the audit history.

DynamoDB point-in-time recovery restores into a new table. An operator must inspect the restored data, update the application configuration deliberately, and re-establish current source freshness. Restored old timestamps must not be made current by hand. See [DynamoDB point-in-time recovery](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/PointInTimeRecovery.html).

Deleting the CloudFormation stack retains the data table, versioned evidence bucket, versioned website bucket, and user pool. Decide separately how long to keep them and whether they should be deleted. Retention can incur ongoing charges. S3 version history and deleted-object markers require explicit handling if you later choose to remove all data.

## 9. What has to be verified in an AWS account

Local automated checks can verify resolver semantics, review validation, repository behavior, and security boundaries without proving external service availability. SAM lint validates template structure; it does not create or exercise resources.

An account-level acceptance run should establish a real Cognito login, public/private route behavior, a bounded source fetch and queued job, scanned-PDF OCR where needed, an approved current pilot instruction, scheduled source freshness changes, and optional model/email behavior. Record what was tested and when. Until that is done, describe the project as supplied with deployment infrastructure and tested local behavior, not as a verified live nationwide service.


## Version 1.1: daily operator workflow

The first pilot is independently operated from public notices; no school partnership or private messaging integration is claimed.

1. Open **Reviewer desk → Sources**. The initial MAMS and Delhi source registrations have purpose-built connectors. Run **Check source** and inspect the actual result; a configured URL is not successful coverage.
2. MAMS discovery checks every advertised archive page, then selects the configured recent publication window. Delhi discovery covers the public index and registered subject keywords. Older unlisted orders and private circulars are not automatically covered. Review the discovery report and collect any older still-effective baseline documents explicitly.
3. Open **Documents**. Read the original; the guided editor is the default. Select the source's actual school/class/date scope and quote each instruction. Authority review requires selecting the registered schools actually covered. A successful preview is still unpublished.
4. For a normal school timetable, select **Regular term timetable**, enter its printed term end and actual weekdays, and cite its supporting original. Routine instructions cannot be created from an authority document or extended indefinitely. They do not establish exams. Do not invent school holidays or teaching days.
5. Dated instructions change matching timetable fields for their applicable dates. A physical-class ban never establishes online attendance. An earlier normal reporting time that violates a new minimum remains a conflict until an actual replacement time is established. A broad reopening cannot silently create a special weekend class.
6. Publish only after checking the preview, exact passages, dates and exceptions. Reject unrelated documents with a reason. Resolve conflicting or withdrawn instructions using the issuer's evidence, not the document upload order.
7. Acknowledge source coverage after the complete check and review. Coverage acknowledgement does not create a timetable or make all instructions public. Recheck the actual parent answers for representative grades and dates.
8. On AWS, enable the stack schedules using the launch guide, then use **Enable automatic checks** for each source. The control is disabled in local mode or when the deployment schedules are off. New documents remain pending review; polling never approves them.

Optional school staff access and upload procedures are in [SCHOOL_PORTAL.md](SCHOOL_PORTAL.md). Only assign a real staff role after verifying that person's authorization for that school. Project reviewers can continue operating the public-source pilot without assigning any staff grants.

Uploaded originals stay private. Parents see the approved excerpts labelled as submitted documents, rather than a fabricated official website URL. An upload does not mark a website as recently checked.
