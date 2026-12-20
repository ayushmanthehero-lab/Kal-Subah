# Kal Subah — problem research and design decisions

Research checked: **14 December 2026**.

Kal Subah answers a narrow question: **for this school, this class, this date, and this activity, what do the reviewed notices actually establish?** A parent with children in different classes should be able to compare the answers and inspect the evidence. The application must also be able to say that the answer is unknown, old, awaiting review, or contradictory.

The historical examples below explain the problem; they are not current school instructions.

## 1. What the primary evidence establishes

The January 2024 Delhi sequence is particularly useful because it contains a withdrawal, different rules for different grades, school-level communication, and a later time restriction. These are documents published by the education authority or school, rather than social-media retellings.

| Document | What it establishes | Consequence for the product |
| --- | --- | --- |
| Delhi Directorate of Education circular **DE.23(3)/Sch.Br./2024/19**, dated **6 January 2024** — [official PDF](https://www.edudel.nic.in/upload/upload_2023_24/19_dt_06012024.pdf) | It explicitly withdraws an earlier order numbered `/18` from the same day concerning extended winter vacation. It says another order may follow. | A withdrawal must have an explicit target. Removing an instruction does not by itself establish a new opening time or imply that attendance is required. |
| Office of the Director of Education order **PS/DE/2024/14**, dated **7 January 2024** — [official PDF](https://it.delhigovt.nic.in/writereaddata/Cir2024525696.pdf) | The decision treats Nursery–V differently from older classes, limits the primary-school physical-class closure to **8–12 January**, and discusses the return after the weekend. | Grade ranges, physical attendance, online teaching, and effective dates must be represented separately. The publication date alone is insufficient. |
| Maharaja Agrasen Model School circular **MAMS/2023-24/84**, dated **7 January 2024** — [school PDF](https://agrasenschool.com/upload/circulars/86721704655024.pdf) | The school communicates the effect of the authority's order to its parents, including primary online classes and arrangements for older students. | A school notice can supply a specific arrangement that an authority notice does not specify. It must remain tied to that school, the right classes, and its supported dates. |
| Delhi Directorate of Education circular **DE.23(3)/Sch.Br./2024/38**, dated **14 January 2024** — [official PDF](https://www.edudel.nic.in/upload/upload_2023_24/38_dt_14012024dir.pdf) | It directs the resumption of physical classes on **15 January** and places bounds on school hours: no start before **09:00** and no classes after **17:00** until further directions. | An earliest permitted start is not an exact start time. A conflicting school time should be surfaced for confirmation, rather than silently selected or rewritten. |

The 6 January and 14 January PDFs were also visually inspected during development. The 7 January authority and school PDFs were available through indexed content from their original publication domains, while direct retrieval was intermittently unsuccessful in the research environment. The application therefore does not claim that these URLs are continuously reachable. Operators must inspect the actual downloaded document before approving a live rule.

The body of the withdrawn `/18` order was not independently archived for this project. A replay that includes a proposed predecessor is labelled **reconstructed**. Its instructional content must not be presented as a verified transcription of that missing original.

## 2. Root causes addressed by this implementation

### The decision depends on several scopes at once

A headline about schools can omit the class range, school category, jurisdiction, activity, or time period. An exam instruction may differ from an instruction for regular classes. Kal Subah requires an explicit scope for each rule and uses separate requests for `regular` and `exam` activities. Empty grade lists and empty activity lists do not act as universal wildcards.

### Three different times matter

An order has an issue time, the system has a first-observed time, and the instruction has an effective date or date range. These are stored separately. Historical replay excludes information issued or observed after its selected knowledge time. This prevents an answer from using tomorrow's correction to claim it knew today's result earlier.

### Newer does not automatically mean replacement

A later notice might apply to a different class or change only one part of an earlier instruction. Kal Subah uses reviewer-approved `withdraws` or `supersedes` relationships. The relationship must be supported by evidence and have a valid issuing source and scope. Partial replacement names the affected rules. An unresolved reference becomes a reason to seek confirmation.

### Compatible information can be combined; incompatible information needs a visible explanation

An authority's minimum opening time can coexist with a school's later exact start. Two incompatible attendance instructions, or an exact start that violates a reviewed minimum, cannot both be confirmed. The resolver reports the conflict and identifies its evidence. It does not treat a language model's preference as an authority hierarchy.

### A successful network request does not prove complete coverage

The software watches registered sources and bounded link patterns. A newly discovered listing, a changed document, pending review, a failed check, or an overdue check changes the confidence of the decision. The interface reports what was monitored and when. It never claims that all school websites, government publications, messaging groups, and private announcements have been checked.

### Text extraction can fail while the underlying PDF remains important

A scanned notice may not contain a text layer. The local workflow can mark it as needing OCR and accept a reviewer transcription. The AWS worker can start an asynchronous Textract text-detection job and collect paginated results. Either route still produces review material. OCR output is not approval, and a model-generated draft is not approval. See [Textract asynchronous operations](https://docs.aws.amazon.com/textract/latest/dg/api-async.html).

## 3. What existing products already do

School communication is an established category. The project's distinction is deliberately narrower than sending announcements.

| Existing capability | Primary product evidence | Kal Subah's proposed contribution |
| --- | --- | --- |
| School messages, attachments, announcements, and parent-app communication | MyClassboard documents [sending announcements](https://help.myclassboard.com/portal/en/kb/articles/how-can-we-send-announcement-3-10-2023) and [communication features](https://kb.myclassboard.com/communication-faqs/). | A decision record that explains applicability and uncertainty across reviewed authority and school notices. |
| Urgent weather/closure alerts and multi-channel school communication | ParentSquare describes [mass notifications](https://www.parentsquare.com/platform/mass-notifications/) and [urgent alerts in its FAQ](https://www.parentsquare.com/resources/faqs/). | Explicit evidence, withdrawn-instruction handling, grade-specific comparisons, and an honest incomplete-coverage state. |
| Official publication of the instructions themselves | The Delhi education authority and school documents listed above. | A readable explanation of what those documents establish for one request, with direct links back to them. |

This review does not establish that no other product implements these features. It also does not establish customer demand, a willingness to pay, or that Kal Subah should replace a school's existing communication system. The useful hypothesis is that evidence-aware resolution can reduce the work required to interpret fragmented instructions. That hypothesis needs observation of parents and school staff using the application.

## 4. Historical, reconstructed, synthetic, and live data

The project keeps these categories distinct:

- **Historical source example:** a bounded replay grounded in an identified source document. It is visibly dated and does not trigger real subscription email.
- **Reconstructed example:** a missing predecessor or illustrative publication sequence is represented only to test relationship handling, with the reconstruction disclosed.
- **Synthetic stress test:** an invented exam exception, stale check, inconsistent date, pending document, or conflicting school time tests the algorithm. It is not asserted to have happened.
- **Live operation:** the configured-source database starts with no approved current notice. The initial answer is unknown until a reviewer has established coverage and approved appropriate evidence.

In particular, continuing a January 7 school time into a later date without documented support would be an assumption. A conflict demonstration that makes that assumption must be marked synthetic. Replay timestamps are controlled examples of what the program knows; they are not claims about the historical minute at which a parent received a circular.

Short excerpts are used as evidence anchors. The full documents are linked at their original publication sites rather than reproduced as a public document collection. Quotes in a rule must match the reviewed document text; the review record stores the source and page. The research notes paraphrase the documents to keep quotations short.

## 5. How the design can be evaluated

The repository's resolver and API tests should be read as tests of explicit behavior, not proof of perfect real-world accuracy. Useful checks include:

| Check | Expected result |
| --- | --- |
| No applicable approved notice | Unknown, with no invented physical attendance or opening time. |
| Grade outside the notice scope | The notice is excluded and the reason remains inspectable. |
| Authority says no earlier than 09:00 | `earliest_start=09:00`; `start_time` remains unset unless separately established. |
| Relevant notice withdrawn by a valid explicit relationship | Its affected instructions no longer decide the result. |
| Withdrawal target missing or mismatched | Needs confirmation; no silent replacement assumption. |
| Relevant source stale, changed, or awaiting review | Confidence is downgraded rather than shown as confirmed. |
| Later notice inserted into an earlier replay | It is excluded by issue/observation time. |
| Reviewer submits a quote absent from the reviewed text | Approval fails. |
| Two reviewers approve the same document version concurrently | One version transition succeeds; the other must reload. |
| Replay opened while subscriptions exist | No real notification is produced by the replay. |

A small user study can compare time to answer a scenario, incorrect decisions, missed uncertainties, and ability to find the supporting passage. It should report actual results and the sample size rather than treating the existence of an interface as evidence of impact.

## 6. Limits that still require operating judgment

The program cannot verify every communication channel or guarantee that a source page has not omitted a notice. A source listing can look unchanged while an external system has been updated elsewhere. A trusted-domain allowlist limits fetches; it is not a digital signature or a guarantee that a document was correctly issued.

Human reviewers remain responsible for issuer identity, jurisdiction, exact dates, grade and activity scope, OCR accuracy, the relationship to prior instructions, and unresolved school-specific arrangements. A parent should use the school's official contact channel when a decision says confirmation is needed. The application does not infer bus pickup times, exam cancellation, attendance exemptions, or an exact start time from absent information.

The current source model and fixtures focus on Delhi examples. Applying it elsewhere requires registering the relevant authority and school sources and reviewing their actual rules. This is not a nationwide coverage claim.

## 7. Primary technical references

The architecture is explained in [AWS_SETUP.md](AWS_SETUP.md) and [OPERATIONS.md](OPERATIONS.md). Relevant official service documentation checked for this implementation includes:

- [SAM HTTP API JWT authorizers](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/serverless-controlling-access-to-apis-oauth2-authorizer.html).
- [Cognito authorization code with PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html).
- [DynamoDB conditional writes and transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html).
- [Lambda event-source configuration for SQS](https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html).
- [CloudFront origin access control for private S3](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html).
- [Bedrock Converse permissions and request model](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html).
- [SES sandbox and production access](https://docs.aws.amazon.com/ses/latest/dg/request-production-access.html).

Local checks and template validation do not establish that this stack has been deployed in a particular AWS account. Cloud authentication, OCR, model access, email delivery, account quotas, and current source accessibility must be checked in the account used for deployment.
