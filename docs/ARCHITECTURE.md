# Architecture and decision rules

## The failure to address

A summary of a school circular is a statement about one document. A parent's question is about a child, a school, an activity, a date, and the currently applicable set of instructions. Those are different operations. A useful answer needs a documented chain from source bytes to a scoped rule to a dated decision.

The application therefore retains source evidence, requires a reviewed interpretation, and computes decisions with explicit rules. AI is optional extraction assistance. It does not resolve conflicts, decide which authority is legitimate, approve an interpretation, or send a parent an invented timetable.

## Data and boundaries

| Record | Purpose and boundary |
| --- | --- |
| School | A supported identity and jurisdiction, with an explicit list of required sources. No linked sources means incomplete coverage. |
| Source | Registered HTTPS hosts, listing URL, literal link keywords, freshness threshold, reviewer coverage acknowledgement, and actual health. |
| Document | Content hash, source URL, observation timestamp, collected-file key, extracted/checked text, review state, and replacement history. |
| Notice | Immutable reviewed rules, issue/effective dates, scoped grades/activities/schools, short evidence passages, and explicit relationships. |
| Staff grant | A verified account's submitter or publisher permission for one school, with revocation and an expected version. It conveys no authority over government sources or another school. |
| Decision | Outcome, uncertainty status, time constraints, evidence, exclusions, coverage, and semantic fingerprint for one request. |
| Job | Observable queue state for collection, source checks, OCR polling, or optional model extraction. Jobs cannot approve notices. |
| Subscription | Owner-scoped school/class/activity and independent today/tomorrow baselines. A new subscription instance cannot revive an old email. |
| Audit / outbox | Transactionally recorded review changes and notification work. Email delivery has an explicit retry limitation. |

SQLite and DynamoDB enforce expected-version updates. DynamoDB stores `pk`, `sk`, an encoded JSON string `payload`, and numeric `version`. Domain dates are evaluated directly at read time. DynamoDB TTL is not used to decide whether a school instruction remains valid.

## Source collection

Only reviewers register sources. A fetch must use HTTPS on port 443, an exact allowed hostname, and a public DNS result. The connection is pinned to the validated public IP while TLS verifies the original hostname. Every redirect is revalidated. IP literals, credentials in URLs, private/reserved DNS answers, unregistered redirect hosts, compression, excessive redirects, and oversized bodies fail the check.

The listing filter uses literal keywords separated by `|`, not arbitrary regular expressions. Too many matching links or no links is an error requiring a better scoped listing. A single reachable PDF cannot prove that no newer circular exists. A complete source check only records success after all selected links are processed and its source configuration still matches the configuration with which it started.

Source-specific connectors add bounded discovery. MAMS traversal checks advertised pagination and row consistency, selects a recent publication window, and rechecks the first page for movement during collection. The Delhi DoE connector reads the current public index, its upload dates and supported document wrappers. Neither connector claims access to private announcements or a complete historical calendar. Checked pages, the discovery window and counts are retained with source health. A recent discovery cutoff never expires an already reviewed instruction.

Initial source discovery and disappeared links require a reviewer to acknowledge coverage. Disappearance does not withdraw a notice. Changing the URL, hosts, geography, or filter clears freshness instead of trusting client-supplied health. A new document remains pending, so known source freshness cannot be mistaken for reviewed instructions.

Collected files use content-derived S3 keys in a private versioned bucket. The record retains the original bytes and hash even after a source file changes. If the same URL changes from A to B and later returns to A's exact bytes, that return is a new observation requiring review, not an automatic resurrection of A's old approval. Reviewer downloads use protected local responses or 60-second S3 links on AWS.

Once a document has been collected, its source's issuer kind, school and geography cannot be reassigned. Register a new source for a different issuer. Publication checks the source version in the same transaction as the notice, document and audit writes. A concurrent source change therefore fails the publication rather than changing what a staff account is authorized to publish.

## Guided review and optional school submissions

An independent app reviewer can operate the public-source pilot without a school partnership. The guided form supplies explicit classes, activities, dates, rules and exact evidence quotations. Government-source notices require explicit selection of supported schools. The server previews the interpretation without publishing; the UI invalidates that preview when the draft changes. Publication repeats the server checks and requires an original-check confirmation and a review note.

The optional School desk requires a verified school-scoped grant. A submitter can provide an original; a publisher can review and publish within the same school. Grant versions are checked atomically with mutations so a revoked role cannot finish a previously authorized publication. Uploads are bounded PDF/text documents, use a private content-derived evidence URN, and preserve the submitted bytes and provenance. Uploading does not impersonate a website fetch, establish public-source freshness, or certify a school affiliation. Source configuration is checked again after parsing an uploaded original. Queued school fetches recheck authorization before execution and commit.

## Text, OCR, and AI

Embedded PDF text is extracted with page markers. Scanned PDFs are sent to asynchronous Textract on AWS. Incomplete or failed OCR never becomes an approved notice. A reviewer can instead transcribe the original and attest that it was inspected. Multi-page transcriptions must preserve `[Page 1]`, `[Page 2]`, and subsequent markers.

Bedrock receives the entire bounded text, the JSON schema, fixed source metadata, and known notice references. Document text is treated as untrusted input and no model tool calls are available. The response must parse as the expected schema. The UI still presents it as a draft. Prompt instructions and schema validation do not prove extraction accuracy; human review is the factual gate.

Before approval, the service verifies source/document identity, supported geography and schools, valid dates/values, exact evidence text and its cited page, and existing same-issuer relationship targets. It refuses future issue timestamps, invented quotations, empty interpretations, or stale editor versions. Irrelevant material can be rejected with a reason; uncertain material stays pending. Approval writes the document state, notice, and audit event in one transaction.

An approved interpretation can also contain a human mistake. **Reopen interpretation** records a separate `INTERPRETATION_RETRACTION`, preserves the old notice and collected bytes, marks coverage pending, and creates a draft with a new interpretation ID. A correction is not represented as an issuer withdrawal or a newly issued school order. It needs the same evidence checks and approval as any other draft.

Existing full-document relationships follow a corrected interpretation only when it belongs to the same active collected original and retains the issuer, publisher reference, and issue date. Partial relationships additionally require the referenced rules' meanings, weekdays, notice type, effective period and school scope to remain identical. Otherwise the dependent interpretation needs review, and cannot confirm an answer using the old, possibly mistaken scope. Only the derived decision view changes; stored relationship records remain intact. A different collected document with the same issuer/reference/issue-date identity cannot be approved as a fresh order. Ambiguous reappearances remain pending until reconciled; adding a supersession label does not silently cancel an earlier withdrawal.

## Ordinary mornings and dated exceptions

A `routine` notice is a reviewed school timetable with explicit term dates (no more than 366 days), named schools and weekdays on every regular-class rule. It never supplies an exam instruction. A missing weekday, holiday calendar or reporting time is not guessed.

Applicable dated instructions override matching routine attendance, exact-time or other default fields for their effective dates; they do not erase the term timetable permanently. Minimum-start and maximum-end restrictions still intersect, so a weaker later bound cannot discard a stricter active one. A change between remote and physical attendance cannot inherit a reporting time from the other mode. An extended general reopening does not automatically create teaching on a routinely closed weekend; a specific date or weekday exception must establish that change. Ordinary compatible timetable rules resume when a temporary exception expires. Two conflicting routine timetables remain unresolved unless an explicit relationship settles them.

## Deterministic resolution

1. Validate the request's school, grade, activity, and school date. Nursery is `-2`, KG is `-1`, and ordinary classes are `1..12`; grade `0` is undefined.
2. Select the knowledge clock. Live uses the actual runtime clock. Replay uses its scenario's fixed cutoff, and the API cannot be tricked into using future evidence through a client-supplied clock.
3. Evaluate every source explicitly linked to the school. Unknown, changed, pending, missing, inconsistent, stale, or failed source checks affect confidence. The freshest one source does not compensate for another missing required source.
4. Exclude notices outside issuer scope, school scope, knowledge time, effective period, grade, or activity. A notice issued, observed, or reviewed after a replay cutoff is omitted entirely, including from the excluded-record list.
5. Apply explicit same-issuer withdrawals and replacements, including named subsets of rules. Later publication by itself is not a supersession. A withdrawn withdrawal does not automatically restore an earlier order. Cycles, ambiguous IDs, unknown references, and incomplete relationships remain unresolved.
6. Apply matching routine weekdays and dated exceptions as described above, then combine compatible constraints. Multiple earliest-start bounds use the most restrictive lower bound; latest-end bounds use the most restrictive upper bound. An exact time must fit all applicable bounds. Conflicting exact times or incompatible attendance instructions produce conflict.
7. Keep `physical_attendance=prohibited` separate from an online instruction. A prohibition alone does not tell a parent whether remote teaching is organized. Exam and regular-class activities are independently scoped.
8. Return a confirmed outcome only when evidence and coverage support it. Non-confirmed results suppress actionable attendance/times while retaining the source evidence and reasons a parent or reviewer needs to resolve the problem.

A replacement can retire an older changed document's rules using its retained original as the relationship target. A changed original that has not been validly retired still blocks confirmation; disappearance or byte replacement alone does not establish a legal withdrawal.

## Notifications and concurrent work

The fingerprint depends on the meaningful result and verification state, not the time of a refresh or the order of identical evidence records. A routine successful recheck should not create a new alert. The server tracks independent today/tomorrow baselines in Asia/Kolkata. At midnight, yesterday's tomorrow baseline remains attached to its school date.

Each real transition advances a sequence for that date. The event key includes the subscription instance, date, sequence, and outcome, so A→B→A→B creates three transitions while repeated processing of the same transition commits once. The baseline update, in-app event, and optional email outbox entry are atomic. Competing workers cannot both commit against the same version.

Before email delivery the notifier checks that the same subscription instance still exists, email is enabled, and the verified address still matches. A short lease prevents ordinary duplicate workers. SES does not provide a transactional commit with this database: a crash after acceptance but before saving the sent state can cause a retry duplicate. Messages include a stable event ID. A polling system can also miss a short-lived intermediate change between polls; it does not claim a continuous official event feed.

## Authentication and client data

AWS uses a public Cognito client with authorization-code flow, S256 PKCE, exact HTTPS callback URLs, and no client secret. The browser keeps tokens in session storage. The API verifies access-token signature, issuer, expiry, token use, and client ID; reviewers additionally require the `reviewers` group. An ID token or a local token header cannot substitute for this check. Email comes from Cognito's verified account attributes, not a caller-supplied recipient string.

The local reviewer token exists only in development and is exposed only through the loopback application configuration. The provided runner binds to `127.0.0.1`, and local host validation rejects arbitrary Host headers. Use the AWS deployment for shared access. A custom proxy or publicly bound development server is outside that local security boundary.

Aliases stay in local browser storage. Public school notices contain no child profile names. Server subscriptions are scoped by the signed-in account. Evidence downloads and review jobs require reviewer or explicitly scoped school-staff authorization. Dynamic frontend content is rendered through DOM text nodes rather than inserting source text as HTML.

## Operational limits

The default infrastructure disables scheduled crawling, Bedrock model access, and application email until configured. Queue visibility, dead-letter handling, function timeouts, logs, and alarms make failed work visible. Health is a result of completed work, never proof merely that a schedule or Lambda exists.

This package is not an audit certification. It has no automatic authority-discovery service, private-school WhatsApp access, human-response guarantee, automatic jurisdiction-wide precedence policy, independently tested accessibility certification, or production load test. The supplied tests cover explicit logic and failure boundaries; your deployed account still requires the acceptance checks in the AWS guide.
