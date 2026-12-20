"""School-scoped submission and guided review, without automatic publication.

An authenticated account is not evidence of a school relationship. A reviewer
must explicitly grant that account access to one registered school. Every staff
mutation carries that grant's version into the same database transaction as the
mutation, so a revoked grant cannot authorize a later commit.

Uploaded originals remain distinct from documents fetched from an official
website. Their URNs identify retained private evidence; they are never presented
as invented links on a school's website. Uploading or reviewing a document does
not attest that a school's public listing has been checked.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re
from pathlib import PurePath
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt, StringConstraints, field_validator

from .acquisition import Download, extract_text
from .models import (
    Activity, ConfirmedTrue, Grade, Identifier, NonemptyText, Notice, Record, RuleField,
    SchoolDate,
)
from .repository import ConflictError
from .service import Service, clean_record, identifier, source_configuration, utcnow


MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BASE64 = ((MAX_UPLOAD_BYTES + 2) // 3) * 4
Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=1500)]
Page = Annotated[StrictInt, Field(ge=1, le=10000)]
StaffRole = Literal["submitter", "publisher"]


class PortalAccessError(PermissionError):
    """Map to HTTP 403; authentication itself belongs to the API layer."""


class GuidedRule(Record):
    id: Identifier | None = None
    field: RuleField
    value: str = Field(min_length=1, max_length=32)
    grades: list[Grade] = Field(min_length=1, max_length=14)
    activities: list[Activity] = Field(min_length=1, max_length=2)
    weekdays: list[Annotated[StrictInt, Field(ge=0, le=6)]] | None = Field(default=None, min_length=1, max_length=7)
    quote: Quote
    page: Page = 1


class GuidedRelation(Record):
    kind: Literal["withdraws", "supersedes"]
    target_notice_id: Identifier
    rule_ids: list[Identifier] = Field(default_factory=list, max_length=500)
    quote: Quote
    page: Page = 1


class GuidedNoticeForm(Record):
    title: NonemptyText
    reference: NonemptyText
    notice_type: Literal["instruction", "routine"] = "instruction"
    issued_date: SchoolDate
    issued_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    effective_from: SchoolDate
    effective_to: SchoolDate | None = None
    supporting_quote: Quote
    supporting_page: Page = 1
    rules: list[GuidedRule] = Field(default_factory=list, max_length=100)
    relations: list[GuidedRelation] = Field(default_factory=list, max_length=100)
    # Authority guidance must name the supported schools actually covered.
    # School staff never choose or widen their own issuing school's scope.
    school_ids: list[Identifier] | None = Field(default=None, min_length=1, max_length=500)

    @field_validator("school_ids")
    @classmethod
    def distinct_schools(cls, value):
        if value is not None and len(value) != len(set(value)):
            raise ValueError("school_ids must not contain duplicate entries")
        return value


class UploadForm(Record):
    source_id: Identifier
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    content_type: Literal["application/pdf", "text/plain"]
    content_base64: str = Field(min_length=4, max_length=MAX_UPLOAD_BASE64)
    confirm_authorized: ConfirmedTrue

    @field_validator("filename")
    @classmethod
    def safe_filename(cls, value: str) -> str:
        if re.search(r"[\x00-\x1f\x7f/\\]", value) or value in (".", ".."):
            raise ValueError("Use the original file's basename without paths or control characters")
        return value

class StaffGrantForm(Record):
    user_sub: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    role: StaffRole = "submitter"
    active: StrictBool = True
    expected_version: Annotated[StrictInt, Field(ge=0)] = 0
    review_note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]


def _subject(who: dict) -> str:
    subject = who.get("sub")
    if not isinstance(subject, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@+\-]{0,255}", subject):
        raise PortalAccessError("An authenticated account identity is required")
    return subject


def is_reviewer(who: dict) -> bool:
    groups = who.get("groups", [])
    return isinstance(groups, list) and "reviewers" in groups


def _review_note(note: str) -> str:
    if not isinstance(note, str) or not 10 <= len(note.strip()) <= 2000:
        raise ValueError("A review note of 10 to 2,000 characters is required")
    return note.strip()


def _version(value: int, *, allow_zero: bool = False) -> int:
    if type(value) is not int or value < (0 if allow_zero else 1):
        raise ValueError("The current integer record version is required")
    return value


def grant_id(school_id: str, user_sub: str) -> str:
    return "grant-" + hashlib.sha256((school_id + "\n" + user_sub).encode("utf-8")).hexdigest()


class SchoolPortal:
    def __init__(self, service: Service):
        self.service = service
        self.store = service.store

    def _school(self, school_id: str) -> dict:
        school = self.store.get("SCHOOL", identifier(school_id))
        if not school:
            raise ValueError("This school has not been registered")
        return school

    def _permit(self, who: dict, school_id: str, *, publish: bool = False) -> list[tuple]:
        subject = _subject(who)
        self._school(school_id)
        if is_reviewer(who):
            return []
        key = grant_id(school_id, subject)
        grant = self.store.get("STAFF_GRANT", key)
        if (not grant or not grant.get("active") or grant.get("school_id") != school_id
                or grant.get("user_sub") != subject or grant.get("role") not in ("submitter", "publisher")):
            raise PortalAccessError("This account has no active staff access to this school")
        if publish and grant["role"] != "publisher":
            raise PortalAccessError("Publishing, rejecting or correcting instructions requires school publisher access")
        # A versioned no-content-change write is an atomic authorization guard.
        # It intentionally advances the grant version; admin revocations must
        # use the latest version, just like other concurrent edits in this app.
        return [("STAFF_GRANT", key, clean_record(grant), grant["version"])]

    def _source(self, source_id: str) -> dict:
        source = self.store.get("SOURCE", identifier(source_id))
        if not source or source.get("kind") != "school" or not source.get("school_id"):
            raise PortalAccessError("The school desk accepts registered school sources only")
        school = self._school(source["school_id"])
        if source_id not in school.get("source_ids", []):
            raise ValueError("Connect this source to its registered school before using the school desk")
        return source

    def _document_access(self, who: dict, doc_id: str, *, publish: bool = False) -> tuple[dict, dict, list[tuple]]:
        _subject(who)
        document = self.store.get("DOCUMENT", identifier(doc_id))
        if not document:
            raise ValueError("Unknown collected document")
        source = self._source(document["source_id"])
        guards = self._permit(who, source["school_id"], publish=publish)
        return document, source, guards

    def bootstrap(self, who: dict) -> dict:
        subject = _subject(who)
        reviewer = is_reviewer(who)
        schools = self.store.list("SCHOOL")
        grants = {} if reviewer else {
            g["school_id"]: g for g in self.store.list("STAFF_GRANT")
            if g.get("user_sub") == subject and g.get("active")
            and g.get("role") in ("submitter", "publisher")
            and g.get("id") == grant_id(g["school_id"], subject)
        }
        schools = [s for s in schools if reviewer or s["id"] in grants]
        allowed = {s["id"]: s for s in schools}
        sources = [
            {k: v for k, v in source.items() if k != "coverage_reviewed_by"}
            for source in self.store.list("SOURCE")
            if source.get("kind") == "school" and source.get("school_id") in allowed
            and source["id"] in allowed[source["school_id"]].get("source_ids", [])
        ]
        return {
            "schools": schools,
            "sources": sources,
            "can_manage_access": reviewer,
            "account_id": subject,
            "permissions": [{"school_id": s["id"], "role": "reviewer" if reviewer else grants[s["id"]]["role"],
                             "can_publish": reviewer or grants[s["id"]]["role"] == "publisher"}
                            for s in schools],
            "notice": "School staff access must be verified and granted by an operator. Registration is not a school partnership.",
        }

    def list_grants(self, who: dict, school_id: str) -> list[dict]:
        _subject(who)
        if not is_reviewer(who):
            raise PortalAccessError("Only a reviewer can manage school staff access")
        self._school(school_id)
        return [g for g in self.store.list("STAFF_GRANT") if g.get("school_id") == school_id]

    def save_grant(self, who: dict, school_id: str, user_sub: str, role: str,
                   active: bool, expected_version: int, review_note: str) -> dict:
        actor = _subject(who)
        if not is_reviewer(who):
            raise PortalAccessError("Only a reviewer can grant or revoke school staff access")
        self._school(school_id)
        form = StaffGrantForm.model_validate({"user_sub": user_sub, "role": role, "active": active,
                                              "expected_version": expected_version, "review_note": review_note})
        _subject({"sub": form.user_sub})
        key = grant_id(school_id, form.user_sub)
        previous = self.store.get("STAFF_GRANT", key)
        if not form.active and not previous:
            raise ValueError("There is no existing school grant to revoke")
        now = utcnow()
        record = {"id": key, "school_id": school_id, "user_sub": form.user_sub,
                  "role": form.role, "active": form.active,
                  "authorization_note": form.review_note, "updated_by": actor, "updated_at": now,
                  "created_at": previous["created_at"] if previous else now,
                  "revoked_at": None if form.active else now}
        self.store.atomic([
            ("STAFF_GRANT", key, record, form.expected_version),
            self.service.audit("school.staff_granted" if form.active else "school.staff_revoked", actor,
                               {"school_id": school_id, "user_sub": form.user_sub, "role": form.role,
                                "review_note": form.review_note}),
        ])
        return self.store.get("STAFF_GRANT", key)  # type: ignore

    def list_documents(self, who: dict, school_id: str | None = None) -> list[dict]:
        context = self.bootstrap(who)
        if school_id is not None:
            self._permit(who, school_id)
        sources = {s["id"] for s in context["sources"] if school_id is None or s["school_id"] == school_id}
        return sorted([d for d in self.store.list("DOCUMENT") if d["source_id"] in sources],
                      key=lambda d: d["created_at"], reverse=True)

    def get_document(self, who: dict, doc_id: str) -> dict:
        document, _, _ = self._document_access(who, doc_id)
        return document

    def list_notices(self, who: dict, school_id: str) -> list[dict]:
        self._permit(who, school_id)
        sources = {s["id"] for s in self.store.list("SOURCE")
                   if s.get("kind") == "school" and s.get("school_id") == school_id}
        return [n for n in self.service.current_notices()
                if n["source_id"] in sources and n["review_status"] == "approved"]

    def upload(self, who: dict, payload: dict) -> dict:
        form = UploadForm.model_validate(payload)
        source = self._source(form.source_id)
        guards = self._permit(who, source["school_id"])
        try:
            content = base64.b64decode(form.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("The uploaded file is not valid base64 data") from exc
        if not content or len(content) > MAX_UPLOAD_BYTES:
            raise ValueError("Upload an original no larger than 2 MiB")
        suffix = PurePath(form.filename).suffix.lower()
        if form.content_type == "application/pdf":
            if suffix != ".pdf" or not content.startswith(b"%PDF-"):
                raise ValueError("A PDF upload must have a .pdf filename and a valid PDF header")
        else:
            if suffix != ".txt":
                raise ValueError("Plain-text originals must use a .txt filename")
            try:
                text = content.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise ValueError("Plain-text originals must use UTF-8 encoding") from exc
            if re.search(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", text):
                raise ValueError("The plain-text original contains unsupported control characters")
            if not 30 <= len(text.strip()) <= self.service.config.max_document_chars:
                raise ValueError("Plain-text originals must contain 30 to 140,000 characters")
        digest = hashlib.sha256(content).hexdigest()
        upload_key = hashlib.sha256((form.source_id + "\n" + digest).encode("utf-8")).hexdigest()
        evidence_url = "urn:kal-subah:upload:" + upload_key
        result = Download(evidence_url, content, form.content_type, digest)
        # Validate structure/pages/size before writing an original or metadata.
        # A valid scan may have no text and will remain pending OCR/transcription.
        extract_text(result, self.service.config)
        return self.service.ingest_download(
            form.source_id, result, _subject(who),
            metadata={"origin_kind": "staff_upload", "original_filename": form.filename,
                      "submitted_by": _subject(who), "submission_authorization_confirmed": True,
                      "submitted_at": utcnow()},
            guard_writes=guards,
            expected_source_config=source_configuration(source),
        )

    def build_candidate(self, document: dict, form: dict | GuidedNoticeForm, *, source: dict | None = None) -> dict:
        """Internal helper; the caller must authorize access to this document.

        The reviewer API can use this for authority sources as well. The public
        school portal always checks school-only scope before calling it.
        """
        if document.get("status") != "pending" or not document.get("text") or document.get("replaced_by"):
            raise ValueError("Choose an active pending document with checked readable text")
        form = form if isinstance(form, GuidedNoticeForm) else GuidedNoticeForm.model_validate(form)
        source = source or self.store.get("SOURCE", document["source_id"])
        if not source or source["id"] != document["source_id"]:
            raise ValueError("The document's registered issuing source is required")
        if source["kind"] == "school":
            school_ids = [source["school_id"]]
            if form.school_ids is not None and set(form.school_ids) != set(school_ids):
                raise ValueError("School instructions cannot name another school's pupils")
        else:
            if not form.school_ids:
                raise ValueError("Select the supported schools actually covered by this authority notice")
            school_ids = form.school_ids
        for school_id in school_ids:
            school = self._school(school_id)
            if school["district"] != source["district"] or school["state"] != source["state"]:
                raise ValueError("The selected school is outside the registered issuer's geography")
            if source["id"] not in school.get("source_ids", []):
                raise ValueError("Connect the selected school to this issuing source before reviewing its instructions")

        def evidence(quote: str, page: int) -> dict:
            return {"source_id": document["source_id"], "document_id": document["id"],
                    "url": document["url"], "quote": quote, "page": page}

        issued_time = form.issued_time or "00:00"
        notes = []
        if form.issued_time is None:
            notes.append("The original supplies an issue date; midnight is a normalized date value, not a claimed publication time.")
        if document.get("origin_kind") == "staff_upload":
            notes.append("Original supplied through the school desk; it was not downloaded from a public official listing.")
        notice = {
            "id": "notice-" + document["id"] + "-v" + str(document["version"]),
            "title": form.title, "reference": form.reference, "notice_type": form.notice_type,
            "source_id": document["source_id"], "document_id": document["id"],
            "issued_at": form.issued_date.isoformat() + "T" + issued_time + ":00+05:30",
            "observed_at": document["observed_at"],
            "effective_from": form.effective_from.isoformat(),
            "effective_to": form.effective_to.isoformat() if form.effective_to else None,
            "school_ids": school_ids, "district": source["district"], "state": source["state"],
            "review_status": "pending", "provenance": "reviewed_source", "note": " ".join(notes),
            "evidence": [evidence(form.supporting_quote, form.supporting_page)],
            "rules": [{"id": rule.id or "rule-" + str(i + 1), "field": rule.field, "value": rule.value,
                       "grades": rule.grades, "activities": rule.activities,
                       "weekdays": rule.weekdays,
                       "evidence": [evidence(rule.quote, rule.page)]} for i, rule in enumerate(form.rules)],
            "relations": [{"kind": relation.kind, "target_notice_id": relation.target_notice_id,
                           "rule_ids": relation.rule_ids, "evidence": [evidence(relation.quote, relation.page)]}
                          for relation in form.relations],
        }
        candidate = Notice.model_validate(notice).model_dump(mode="json")
        # Preview and approval share precisely the same service validation.
        # The service's candidate has an approval-shaped status for strict
        # model checks, but this read-only operation must expose it as a draft.
        validated, current = self.service.validate_candidate(document["id"], candidate)
        if current["version"] != document["version"]:
            raise ConflictError("The original changed during preview. Reload it and check the updated text.")
        validated.update(review_status="pending", reviewed_at=None)
        return validated

    def preview(self, who: dict, doc_id: str, form: dict) -> dict:
        document, source, _ = self._document_access(who, doc_id)
        return {"notice": self.build_candidate(document, form, source=source),
                "document_id": document["id"], "expected_version": document["version"],
                "preview_label": "Draft only. No instruction is published until an authorized reviewer confirms the original and approves."}

    def approve(self, who: dict, doc_id: str, form: dict, expected_version: int,
                review_note: str, confirm_original_viewed: bool) -> dict:
        if confirm_original_viewed is not True:
            raise ValueError("Confirm that you checked the collected original before publishing")
        document, source, guards = self._document_access(who, doc_id, publish=True)
        notice = self.build_candidate(document, form, source=source)
        return self.service.approve(document["id"], notice, _version(expected_version),
                                    _review_note(review_note), _subject(who), guard_writes=guards)

    def reject(self, who: dict, doc_id: str, expected_version: int, review_note: str) -> dict:
        document, _, guards = self._document_access(who, doc_id, publish=True)
        return self.service.reject(document["id"], _version(expected_version), _review_note(review_note),
                                   _subject(who), guard_writes=guards)

    def transcribe(self, who: dict, doc_id: str, text: str, expected_version: int,
                   review_note: str, confirm_original_viewed: bool) -> dict:
        if confirm_original_viewed is not True:
            raise ValueError("Confirm that the transcription was checked against the collected original")
        document, _, guards = self._document_access(who, doc_id, publish=True)
        return self.service.transcribe(document["id"], text, _version(expected_version),
                                       _review_note(review_note), _subject(who), guard_writes=guards)

    def reopen(self, who: dict, doc_id: str, expected_version: int, review_note: str) -> dict:
        document, _, guards = self._document_access(who, doc_id, publish=True)
        return self.service.reopen(document["id"], _version(expected_version), _review_note(review_note),
                                  _subject(who), guard_writes=guards)
