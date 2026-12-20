"""Validated public records for the deterministic school-notice resolver.

Dates are civil school dates. Timestamps must carry a timezone; silently treating
an unqualified timestamp as IST or UTC would make historical replay unreliable.
Review and network permissions are enforced by the API, not by these models.
"""

from __future__ import annotations

import re
from datetime import date as Date, datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field,
    StrictBool, StrictInt, StringConstraints, field_validator, model_validator,
)


def _timestamp_input(value: object) -> object:
    if not isinstance(value, (str, datetime)):
        raise ValueError("timestamps must be timezone-qualified ISO strings or datetimes")
    return value


def _date_input(value: object) -> object:
    if isinstance(value, datetime) or not isinstance(value, (str, Date)):
        raise ValueError("school dates must be YYYY-MM-DD dates, not timestamps")
    if isinstance(value, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("school dates must use YYYY-MM-DD")
    return value


def _confirmed(value: object) -> bool:
    if type(value) is not bool or value is not True:
        raise ValueError("An explicit true confirmation is required")
    return True


Timestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp_input)]
ConfirmedTrue = Annotated[Literal[True], BeforeValidator(_confirmed)]
SchoolDate = Annotated[Date, BeforeValidator(_date_input)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                             max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Grade = Annotated[StrictInt, Field(ge=-2, le=12)]
Activity = Literal["regular", "exam"]
Mode = Literal["live", "replay"]
Attendance = Literal["physical", "remote", "closed", "unknown"]
RuleField = Literal["attendance", "physical_attendance", "start_time", "earliest_start",
                    "latest_end", "exam", "online"]


def _distinct(values: list, label: str) -> list:
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must not contain duplicate entries")
    return values


def _grades(values: list[int]) -> list[int]:
    if 0 in values:
        raise ValueError("grade 0 is not defined; use -2 for nursery, -1 for KG, or 1..12")
    return _distinct(values, "grades")


def _http_url(value: str) -> str:
    if len(value) > 2048:
        raise ValueError("URL is too long")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("an absolute http(s) URL is required")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URLs must not contain credentials")
    return value


def _evidence_url(value: str) -> str:
    # Uploaded originals are private application records, never invented URLs
    # on a school's website. The UI labels these as submitted evidence.
    if re.fullmatch(r"urn:kal-subah:upload:[a-f0-9]{64}", value):
        return value
    return _http_url(value)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class School(Record):
    id: Identifier
    name: NonemptyText
    district: NonemptyText
    state: NonemptyText
    source_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"

    @field_validator("source_ids")
    @classmethod
    def distinct_sources(cls, value: list[str]) -> list[str]:
        return _distinct(value, "source_ids")


class Source(Record):
    # The registry also stores worker bookkeeping. Only the server may change
    # health; preserving selected operational fields keeps coverage fail-closed.
    model_config = ConfigDict(extra="ignore", validate_assignment=True)
    id: Identifier
    name: NonemptyText
    url: str
    kind: Literal["authority", "school"]
    school_id: Identifier | None = None
    district: NonemptyText
    state: NonemptyText
    allowed_hosts: list[str] = Field(default_factory=list, max_length=20)
    link_pattern: str = Field(default=".pdf", min_length=1, max_length=2429)
    connector_type: Literal["generic", "mams", "delhi_doe"] = "generic"
    max_listing_pages: Annotated[StrictInt, Field(ge=1, le=20)] = 10
    max_discovered_documents: Annotated[StrictInt, Field(ge=1, le=200)] = 100
    lookback_days: Annotated[StrictInt, Field(ge=1, le=366)] = 90
    checked_pages: list[str] = Field(default_factory=list, max_length=20)
    collection_window_start: str | None = None
    collection_report: dict = Field(default_factory=dict)
    max_age_minutes: Annotated[StrictInt, Field(ge=1, le=10080)] = 120
    last_success_at: Timestamp | None = None
    last_checked_at: Timestamp | None = None
    status: Literal["unconfigured", "healthy", "error", "changed"] = "unconfigured"
    pending_review: StrictBool = False
    coverage_note: str = Field(default="Only this registered source is monitored.", max_length=2000)
    version: Annotated[StrictInt, Field(ge=1)] = 1
    monitor_enabled: StrictBool = False
    known_links: list[str] = Field(default_factory=list, max_length=10000)
    listing_sha256: str | None = None
    last_error: str | None = Field(default=None, max_length=4000)
    coverage_review_required: StrictBool = False
    coverage_reviewed_by: str | None = None
    coverage_reviewed_at: Timestamp | None = None

    _valid_url = field_validator("url")(_http_url)

    @field_validator("allowed_hosts")
    @classmethod
    def valid_hosts(cls, value: list[str]) -> list[str]:
        normalized = []
        for host in value:
            host = host.strip().lower().rstrip(".")
            if not host or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
                raise ValueError("allowed_hosts must contain exact host names, without schemes, paths or wildcards")
            normalized.append(host)
        return _distinct(normalized, "allowed_hosts")

    @field_validator("link_pattern")
    @classmethod
    def valid_link_pattern(cls, value: str) -> str:
        alternatives = [part.strip() for part in value.split("|")]
        if len(alternatives) > 30 or any(not part or len(part) > 80 for part in alternatives):
            raise ValueError("link_pattern must have 1..30 nonempty literal keywords, each at most 80 characters")
        return "|".join(alternatives)

    @model_validator(mode="after")
    def source_scope(self) -> "Source":
        if self.kind == "school" and not self.school_id:
            raise ValueError("a school source must identify its school")
        if self.kind == "authority" and self.school_id:
            raise ValueError("an authority source cannot impersonate a school source")
        return self


class Evidence(Record):
    source_id: Identifier
    document_id: Identifier
    url: str
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    page: Annotated[StrictInt, Field(ge=1, le=10000)] = 1

    _valid_url = field_validator("url")(_evidence_url)


class Rule(Record):
    id: Identifier
    field: RuleField
    value: str = Field(min_length=1, max_length=32)
    grades: list[Grade] = Field(min_length=1, max_length=14)
    activities: list[Activity] = Field(min_length=1, max_length=2)
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)
    school_ids: list[Identifier] | None = Field(default=None, min_length=1, max_length=500)
    weekdays: list[Annotated[StrictInt, Field(ge=0, le=6)]] | None = Field(default=None, min_length=1, max_length=7)

    _valid_grades = field_validator("grades")(_grades)

    @field_validator("activities", "school_ids", "weekdays")
    @classmethod
    def distinct_scope(cls, value: list | None) -> list | None:
        return _distinct(value, "scope") if value is not None else None

    @model_validator(mode="after")
    def field_value(self) -> "Rule":
        choices = {
            "attendance": {"physical", "remote", "closed"},
            "physical_attendance": {"prohibited"},
            "exam": {"scheduled", "cancelled", "confirm"},
            "online": {"scheduled", "optional", "none", "confirm"},
        }
        if self.field in choices and self.value not in choices[self.field]:
            raise ValueError(f"invalid {self.field} value")
        if self.field in {"start_time", "earliest_start", "latest_end"}:
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", self.value):
                raise ValueError("times must use 24-hour HH:MM")
        return self


class NoticeRelation(Record):
    kind: Literal["withdraws", "supersedes"]
    target_notice_id: Identifier
    rule_ids: list[Identifier] = Field(default_factory=list, max_length=500)
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)

    @field_validator("rule_ids")
    @classmethod
    def distinct_rules(cls, value: list[str]) -> list[str]:
        return _distinct(value, "rule_ids")


# Descriptive alias for callers constructing draft extraction records.
Relation = NoticeRelation


class Notice(Record):
    id: Identifier
    title: NonemptyText
    source_id: Identifier
    document_id: Identifier
    reference: NonemptyText
    issued_at: Timestamp
    observed_at: Timestamp
    effective_from: SchoolDate
    effective_to: SchoolDate | None = None
    school_ids: list[Identifier] = Field(default_factory=list, max_length=500)
    district: NonemptyText
    state: NonemptyText
    review_status: Literal["approved", "pending", "rejected"] = "pending"
    rules: list[Rule] = Field(default_factory=list, max_length=500)
    relations: list[NoticeRelation] = Field(default_factory=list, max_length=100)
    evidence: list[Evidence] = Field(default_factory=list, max_length=20)
    integrity_status: Literal["current", "changed"] = "current"
    reviewed_at: Timestamp | None = None
    provenance: Literal["reviewed_source", "synthetic", "reconstructed_reference"] = "reviewed_source"
    note: str = Field(default="", max_length=4000)
    notice_type: Literal["instruction", "routine"] = "instruction"

    @field_validator("school_ids")
    @classmethod
    def distinct_schools(cls, value: list[str]) -> list[str]:
        return _distinct(value, "school_ids")

    @model_validator(mode="after")
    def valid_notice(self) -> "Notice":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to precedes effective_from")
        if self.notice_type == "routine":
            if self.effective_to is None or (self.effective_to - self.effective_from).days > 366:
                raise ValueError("A regular timetable needs an explicit term end within 366 days")
            if not self.school_ids or not self.rules:
                raise ValueError("A regular timetable needs an explicit school and supported instructions")
            if any(not r.weekdays or r.activities != ["regular"] for r in self.rules):
                raise ValueError("Every regular timetable instruction needs weekdays and regular classes only")
        _distinct([rule.id for rule in self.rules], "rule IDs within a notice")
        for rule in self.rules:
            if self.school_ids and rule.school_ids is not None:
                if not set(rule.school_ids).issubset(self.school_ids):
                    raise ValueError("a rule may narrow, but cannot widen, its notice's school scope")
            if self.review_status == "approved" and not (rule.evidence or self.evidence):
                raise ValueError("approved instructions require evidence")
        for relation in self.relations:
            if relation.target_notice_id == self.id:
                raise ValueError("a notice cannot withdraw or supersede itself")
            if self.review_status == "approved" and not relation.evidence:
                raise ValueError("approved relationships require explicit evidence")
        all_evidence = self.evidence + [e for r in self.rules for e in r.evidence]
        all_evidence += [e for relation in self.relations for e in relation.evidence]
        for evidence in all_evidence:
            if evidence.source_id != self.source_id or evidence.document_id != self.document_id:
                raise ValueError("evidence must belong to the notice's own source and document")
        return self


class DecisionRequest(Record):
    school_id: Identifier
    grade: Grade
    date: SchoolDate
    activity: Activity = "regular"
    mode: Mode = "live"
    scenario_id: Identifier | None = None
    known_as_of: Timestamp | None = None

    @field_validator("grade")
    @classmethod
    def valid_grade(cls, value: int) -> int:
        _grades([value])
        return value

    @model_validator(mode="after")
    def clocks_are_separate(self) -> "DecisionRequest":
        if self.mode == "live" and (self.known_as_of is not None or self.scenario_id is not None):
            raise ValueError("historical clocks and scenarios can only be used in replay mode")
        return self


class Reason(Record):
    code: Identifier
    message: str
    notice_ids: list[str] = Field(default_factory=list)


class ExcludedNotice(Record):
    id: Identifier
    reason: str


class CoverageSource(Record):
    id: Identifier
    name: str
    url: str | None = None
    kind: str | None = None
    status: str
    last_success_at: Timestamp | None = None
    last_checked_at: Timestamp | None = None
    max_age_minutes: int | None = None
    age_minutes: float | None = None
    pending_review: bool = False
    fresh: bool = False
    issue: str | None = None
    coverage_note: str = ""


class Coverage(Record):
    status: Literal["fresh", "stale", "incomplete"]
    sources: list[CoverageSource]
    note: str


class Decision(Record):
    id: str
    school_id: str
    school_name: str
    grade: int
    date: SchoolDate
    activity: Activity
    mode: Mode
    status: Literal["confirmed", "needs_confirmation", "unknown", "stale", "conflict"]
    attendance: Attendance
    start_time: str | None
    earliest_start: str | None
    latest_end: str | None
    exam: str | None
    online: str | None
    headline: str
    summary: str
    reasons: list[Reason]
    evidence: list[Evidence]
    applied_notice_ids: list[str]
    excluded_notices: list[ExcludedNotice]
    checked_at: Timestamp
    last_verified_at: Timestamp | None
    coverage: Coverage
    fingerprint: str
