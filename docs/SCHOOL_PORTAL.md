# School desk: scoped submissions and guided review

The first launch can be operated independently using reviewed public school and
education-department documents. Registering a school or collecting its public
circulars does **not** establish a partnership, school endorsement, or access to
private parent communications.

The optional School desk provides a practical path for a school that later
authorizes a staff member to participate. It also lets an authorized project
reviewer work through school documents using a form rather than writing JSON.
Originals, dates, class scope and quotations remain part of every decision.

## Access and responsibilities

| Account | What it can do |
| --- | --- |
| Signed-in parent without a staff grant | Use parent features. It receives no school-desk access merely by signing in. |
| School submitter | Read its school's collected documents, upload an authorized original and preview a draft interpretation. It cannot publish, reject or reopen instructions. |
| School publisher | Perform the submitter actions and explicitly approve, reject, transcribe or reopen documents for its own registered school sources. |
| Project reviewer | Manage school-specific grants and review registered sources. This role alone does not mean the account is a school employee. |

A school grant is bound to the account's Cognito subject identifier and one
registered school. An email address, claimed school name or email domain alone
does not confer permission. The operator must verify the person's authority
through a suitable school channel before recording the grant and its reason.
Do not create a grant on behalf of a school that has not authorized one.

School staff cannot register or take over a different school's source, publish
education-department orders, or read another school's private submitted
originals. Project reviewers use the separate reviewer workflow for authority
documents.

### Granting access

1. Register the school and its issuing source, and link the source to that
   school's `source_ids`.
2. Ask the authorized staff member to sign in. Their School desk context exposes
   their own account identifier; use that exact identifier for the grant.
3. Record how the school authorization was checked. Begin with **submitter**
   unless that person is explicitly responsible for approving instructions.
4. The staff member refreshes the School desk. Only the granted school and its
   linked school sources become available.
5. Revoke the grant when the relationship ends. Revocation preserves its audit
   history rather than deleting the record.

Every staff mutation includes a version check on the grant in the same
transaction as the document or notice mutation. A revocation that commits first
prevents an in-flight publication from committing with the previous grant.
If a grant-management screen reports a concurrent-change error, refresh it
before submitting the intended change again.

## Collecting an original

Public official URLs remain the preferred source for the independent pilot.
When an original must be submitted directly, the School desk accepts:

- A PDF no larger than **2 MiB**, up to **25 pages**. Encrypted or unreadable PDFs
  are rejected. A valid scan with no embedded text waits for OCR or a checked
  transcription.
- A UTF-8 `.txt` original containing **30–140,000 characters**, also within the
  2 MiB byte limit.

Uploading requires an explicit confirmation that the submitter is authorized
to provide the document. Supply school instructions, not pupil lists, marks,
addresses, medical details or other information unnecessary for the attendance
question. Publication quotes are visible in parent answers; the original itself
remains in the authenticated evidence store.

The app retains the exact original bytes, content hash, upload origin and
server-authenticated submitter. It does not fabricate a school website URL for
an uploaded file. Private upload evidence uses an internal
`urn:kal-subah:upload:…` identifier; the School desk provides the authenticated
original download separately. The parent interface should label this as an
uploaded original, with the source and reviewed passage, rather than displaying
the identifier as an external link.

A repeated upload of the same bytes to the same source is idempotent. A filename
alone does not establish that one notice replaces another. Explicit replacement
or withdrawal instructions still require evidence and a reviewed target.

## Reviewing through the guided form

The reviewer enters:

| Field | Required interpretation |
| --- | --- |
| Title and reference | Copy the original's identity. Do not invent a new reference to bypass a duplicate publication. |
| Issue date | The document's date, distinct from the upload date. If a time is absent, it is stored as a normalized date value; midnight is not a claimed publication time. |
| Effective dates | The period to which the instructions apply. Resolve words such as “tomorrow” using the document's issue date. |
| Supporting passage and page | An exact passage from the checked original. |
| Instruction rows | Field, value, class selection, regular/exam activity and its own quoted passage/page. |
| Replacement or withdrawal | A previously reviewed notice from the same issuing source, with an explicit supporting passage. A partial replacement names the particular rule IDs. |

Examples of distinctions the form preserves:

- “Physical classes suspended” can be entered as a physical-attendance
  prohibition; it does not imply mandatory online classes.
- “Not before 9 AM” is an **earliest start**, not an exact reporting time.
- A regular-class closure does not establish what happens to an examination.
- School staff instructions are automatically limited to their issuing school.
  For guided authority review, the operator must explicitly select the
  registered schools that the authority document actually covers.

Preview runs the same evidence, page, date, relationship and publication-identity
validation as approval. It makes no database publication and returns
`review_status: pending`. It does not verify the human meaning of a quote by
itself; the authorized reviewer must still read the original.

Publishing requires the current document version, a substantive review note and
an explicit confirmation that the original was checked. A concurrent change to
the document or grant prevents a partial approval. Earlier published records
remain immutable. Use **Reopen interpretation** to correct a mistaken reading;
use a newly issued notice and an evidenced relationship for an actual school
withdrawal or replacement.

## What an upload does not establish

Submitting or approving a document does not advance a website's last successful
check time or establish that all relevant announcements have been collected.
The normal source-coverage rules still apply. An unconfigured, stale, failed or
incomplete source can prevent a confirmed parent answer even after a document
has been reviewed.

This version therefore does not solve private-only school coverage merely by
adding an upload button. A school adopting a staff-only publication channel
would need an explicit operating agreement and a separately designed coverage
attestation process. Until then, the desk complements the registered public
source checks.

## Backend integration contract

`backend/kal_subah/school_portal.py` contains the following application methods.
The HTTP layer supplies the authenticated identity; the request body must never
choose the actor or override Cognito groups.

- `bootstrap(who)` returns only permitted schools/sources and per-school roles.
- `save_grant(...)` and `list_grants(...)` are reviewer-only.
- `upload(who, payload)` accepts a strict base64 upload body and returns a pending
  document, or a scan awaiting text extraction.
- `list_documents(...)`, `get_document(...)` and `list_notices(...)` check school
  scope before exposing documents or possible replacement targets.
- `preview(...)` returns a validated draft and its document version.
- `approve(...)`, `reject(...)`, `transcribe(...)` and `reopen(...)` enforce
  publisher scope and pass grant-version guards to the service transaction.
- `build_candidate(document, form, source=...)` is an **internal** helper for
  the already-authenticated reviewer workflow. It does not authorize access by
  itself. Do not expose it as an unauthenticated endpoint.

Map `PortalAccessError` to HTTP **403**. Keep validation errors distinct from
concurrent-change **409** responses. Only the upload route needs a request-body
limit large enough for a 2 MiB original encoded as base64; preserve the smaller
limit for ordinary form and review requests.

The original download route must call the scoped `get_document` check before
reading local evidence or producing a short-lived private S3 download URL.
Never use a public S3 ACL or share an administrative session to make the desk
accessible.

## Verification

Run:

```bash
python -m pytest -q backend/tests/test_school_portal.py
```

The tests cover explicit grants, submitter/publisher differences, revocation
before and during a mutation, cross-school/authority isolation, original byte
preservation, duplicate uploads, malformed and oversized inputs, scanned and
encrypted PDFs, quoted evidence, date/class validation, stale document versions,
two-child decisions, lower-bound times, unverified source coverage and
correction history. The data in those tests is synthetic and is never loaded
into the live application store.
