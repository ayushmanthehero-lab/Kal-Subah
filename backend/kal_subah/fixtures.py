"""Read-only historical replays and conspicuously labelled synthetic cases.

Actual circulars supply the quoted instructions. Their issue *dates* are known;
midnight issue timestamps, observation/review times and source-health snapshots
are deterministic demonstration metadata, not reconstructed monitoring logs.
No fixture is inserted into the live notice store. Every getter returns a copy.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta

from .models import Notice, School, Source


MAMS = "mams-delhi"
EXAMPLE = "example-school"
DOE = "delhi-doe"
MAMS_SOURCE = "mams-circulars"
DEMO_AUTHORITY = "synthetic-authority"
DEMO_SCHOOL = "synthetic-school"
ALL_GRADES = [-2, -1, *range(1, 13)]
PRIMARY = [-2, -1, 1, 2, 3, 4, 5]
SENIOR = list(range(6, 13))
WITHDRAWAL_URL = "https://www.edudel.nic.in/upload/upload_2023_24/19_dt_06012024.pdf"
JAN7_URL = "https://it.delhigovt.nic.in/writereaddata/Cir2024525696.pdf"
JAN14_URL = "https://www.edudel.nic.in/upload/upload_2023_24/38_dt_14012024dir.pdf"
MAMS_URL = "https://agrasenschool.com/upload/circulars/86721704655024.pdf"

_SCHOOLS = [
    {"id": MAMS, "name": "Maharaja Agrasen Model School, Pitampura", "district": "Delhi",
     "state": "Delhi", "source_ids": [DOE, MAMS_SOURCE], "timezone": "Asia/Kolkata"},
    {"id": EXAMPLE, "name": "Example School — synthetic demo only", "district": "Delhi",
     "state": "Delhi", "source_ids": [DEMO_AUTHORITY, DEMO_SCHOOL], "timezone": "Asia/Kolkata"},
]

_LIVE_SOURCES = [
    {"id": DOE, "name": "Delhi Directorate of Education", "url": "https://www.edudel.nic.in/mis/misadmin/frmCircular.aspx",
     "kind": "authority", "school_id": None, "district": "Delhi", "state": "Delhi",
     "allowed_hosts": ["www.edudel.nic.in", "edudel.nic.in", "it.delhigovt.nic.in"],
     "link_pattern": "school branch|co-ordination|holiday|vacation|physical|online|grap|closure|reopen|exam|cold|fog|timing|suspend|resum|winter",
     "connector_type": "delhi_doe", "max_listing_pages": 1,
     "max_discovered_documents": 40, "lookback_days": 90, "max_age_minutes": 120,
     "last_success_at": None, "last_checked_at": None, "status": "unconfigured", "pending_review": False,
     "coverage_review_required": True,
     "coverage_note": "Unverified connector configuration. The current public circular index and selected title keywords need a successful runtime check and baseline review. Authenticated and older unlisted circulars are not covered."},
    {"id": MAMS_SOURCE, "name": "MAMS official circular listing", "url": "https://agrasenschool.com/e_circular.php",
     "kind": "school", "school_id": MAMS, "district": "Delhi", "state": "Delhi",
     "allowed_hosts": ["agrasenschool.com", "www.agrasenschool.com"],
     "link_pattern": "/admin/uploads/circulars/|/upload/circulars/", "max_age_minutes": 120,
     "connector_type": "mams", "max_listing_pages": 10,
     "max_discovered_documents": 40, "lookback_days": 90,
     "last_success_at": None, "last_checked_at": None, "status": "unconfigured", "pending_review": False,
     "coverage_review_required": True,
     "coverage_note": "Unverified connector configuration. All advertised public circular pages must pass discovery, then recent documents and the older still-effective baseline must be reviewed. Private school messages are not monitored."},
]


def get_schools() -> list[dict]:
    return [School.model_validate(item).model_dump(mode="json") for item in deepcopy(_SCHOOLS)]


def get_sources() -> list[dict]:
    """Real source registrations with blank health; no historic success leaks."""
    return [Source.model_validate(item).model_dump(mode="json") for item in deepcopy(_LIVE_SOURCES)]


def _evidence(source: str, document: str, url: str, quote: str) -> dict:
    return {"source_id": source, "document_id": document, "url": url, "quote": quote, "page": 1}


def _rule(identifier: str, field: str, value: str, evidence: dict,
          grades: list[int] | None = None, activities: list[str] | None = None) -> dict:
    return {"id": identifier, "field": field, "value": value, "grades": grades or ALL_GRADES,
            "activities": activities or ["regular"], "evidence": [evidence]}


def _notice(identifier: str, source: str, document: str, title: str, reference: str,
            issued_date: str, effective_from: str, effective_to: str | None,
            observed: str, rules: list[dict], school_ids: list[str] | None = None,
            evidence: list[dict] | None = None, relations: list[dict] | None = None,
            synthetic: bool = False, **extra) -> dict:
    record = {
        "id": identifier, "title": title, "source_id": source, "document_id": document,
        "reference": reference, "issued_at": f"{issued_date}T00:00:00+05:30", "observed_at": observed,
        "effective_from": effective_from, "effective_to": effective_to,
        "school_ids": school_ids or [], "district": "Delhi", "state": "Delhi",
        "review_status": "approved", "rules": rules, "relations": relations or [],
        "evidence": evidence or [], "integrity_status": "current", "reviewed_at": observed,
        "provenance": "synthetic" if synthetic else "reviewed_source",
        "note": ("Synthetic demonstration instructions, not a real school's notice." if synthetic else
                 "Historical source; observation times, midnight issue timestamps and coverage health are simulated replay metadata."),
    }
    record.update(extra)
    return Notice.model_validate(record).model_dump(mode="json")


def _fresh_sources(cutoff: str, synthetic: bool = False) -> list[dict]:
    if synthetic:
        sources = [
            {"id": DEMO_AUTHORITY, "name": "Example authority — synthetic", "url": "https://example.invalid/authority/notices",
             "kind": "authority", "school_id": None, "district": "Delhi", "state": "Delhi", "allowed_hosts": ["example.invalid"]},
            {"id": DEMO_SCHOOL, "name": "Example school — synthetic", "url": "https://example.invalid/school/notices",
             "kind": "school", "school_id": EXAMPLE, "district": "Delhi", "state": "Delhi", "allowed_hosts": ["example.invalid"]},
        ]
    else:
        sources = deepcopy(_LIVE_SOURCES)
    checked = (datetime.fromisoformat(cutoff) - timedelta(minutes=10)).isoformat()
    for source in sources:
        source.update(status="healthy", last_success_at=checked, last_checked_at=checked,
                      max_age_minutes=120, pending_review=False, coverage_review_required=False,
                      coverage_note="Frozen replay health snapshot; this is not a claim that monitoring ran on this historical date.")
    return [Source.model_validate(source).model_dump(mode="json") for source in sources]


def _withdrawal_notices() -> list[dict]:
    reference = "DE.23(3)/Sch.Br./2024/18"
    reference_evidence = _evidence(DOE, "delhi-2024-19-document", WITHDRAWAL_URL,
                                   "No.DE.23(3)/Sch.Br./2024/18")
    withdrawal_evidence = _evidence(DOE, "delhi-2024-19-document", WITHDRAWAL_URL,
                                    "Winter Vacation stands withdrawn with immediate effect.")
    stub = _notice(
        "delhi-2024-18-reference", DOE, "delhi-2024-19-document",
        "Referenced extension — original text unavailable", reference,
        "2024-01-06", "2024-01-06", None, "2024-01-06T20:00:00+05:30", [],
        evidence=[reference_evidence], provenance="reconstructed_reference",
        note="Reference-only stub established by order 19. Original instructions and their date range are not reconstructed. It contains no attendance rules.",
    )
    withdrawal = _notice(
        "delhi-2024-19-withdrawal", DOE, "delhi-2024-19-document",
        "Delhi withdraws the referenced extension", "DE.23(3)/Sch.Br./2024/19",
        "2024-01-06", "2024-01-06", None, "2024-01-06T20:05:00+05:30", [],
        relations=[{"kind": "withdraws", "target_notice_id": stub["id"], "rule_ids": [], "evidence": [withdrawal_evidence]}],
    )
    return [stub, withdrawal]


def _jan7_notices() -> list[dict]:
    prohibition = _evidence(DOE, "delhi-2024-14-document", JAN7_URL,
                            "no classes for Primary Sections (Nursery to Class V) in physical mode")
    government = _notice(
        "delhi-2024-14-primary", DOE, "delhi-2024-14-document", "Primary physical classes suspended",
        "PS/DE/2024/14", "2024-01-07", "2024-01-08", "2024-01-12", "2024-01-07T19:00:00+05:30",
        [_rule("primary-physical-prohibited", "physical_attendance", "prohibited", prohibition, PRIMARY)],
        note="Subset of the historical circular used in this replay: the primary physical-class prohibition. The school circular provides its own online and senior arrangements. Replay observation times are simulated.",
    )
    doc = "mams-2024-84-document"
    remote = _evidence(MAMS_SOURCE, doc, MAMS_URL, "ONLINE CLASSES AS PER SCHEDULE")
    physical = _evidence(MAMS_SOURCE, doc, MAMS_URL, "SCHOOL WILL REMAIN OPEN FOR CLASSES VI TO XII")
    start = _evidence(MAMS_SOURCE, doc, MAMS_URL, "08.00 a.m.")
    end = _evidence(MAMS_SOURCE, doc, MAMS_URL, "2.15 PM")
    school = _notice(
        "mams-2024-84", MAMS_SOURCE, doc, "MAMS primary online and senior physical arrangements",
        "MAMS/2023-24/84", "2024-01-07", "2024-01-08", "2024-01-12", "2024-01-07T19:10:00+05:30",
        [_rule("mams-primary-mode", "attendance", "remote", remote, PRIMARY),
         _rule("mams-primary-online", "online", "scheduled", remote, PRIMARY),
         _rule("mams-senior-mode", "attendance", "physical", physical, SENIOR),
         _rule("mams-senior-start", "start_time", "08:00", start, SENIOR),
         _rule("mams-senior-end", "latest_end", "14:15", end, SENIOR)], [MAMS],
        note="Replay is deliberately bounded to Jan 8–12; it does not assert that the older senior reporting time remained current after that window. Observation times are simulated.",
    )
    return [government, school]


def _jan14_notice() -> dict:
    document = "delhi-2024-38-document"
    physical = _evidence(DOE, document, JAN14_URL, "all classes will be held in Physical mode")
    earliest = _evidence(DOE, document, JAN14_URL, "No school will start before 9 a.m.")
    end = _evidence(DOE, document, JAN14_URL, "after 5 p.m.")
    return _notice(
        "delhi-2024-38", DOE, document, "Schools reopen with a later permissible start",
        "DE.23(3)/Sch.Br./2024/38", "2024-01-14", "2024-01-15", None, "2024-01-14T19:00:00+05:30",
        [_rule("jan15-physical", "attendance", "physical", physical),
         _rule("jan15-start-bound", "earliest_start", "09:00", earliest),
         _rule("jan15-end-bound", "latest_end", "17:00", end)],
    )


def _synthetic_base(identifier: str = "sample-school-hours", start: str = "08:00") -> dict:
    document = identifier + "-document"
    evidence = _evidence(DEMO_SCHOOL, document, f"https://example.invalid/{identifier}.pdf",
                         f"Synthetic example: regular physical classes start at {start}.")
    return _notice(identifier, DEMO_SCHOOL, document, "Synthetic school hours", "SAMPLE/HOURS",
                   "2026-01-10", "2026-01-12", "2026-01-16", "2026-01-10T18:00:00+05:30",
                   [_rule("sample-attendance", "attendance", "physical", evidence),
                    _rule("sample-start", "start_time", start, evidence)], [EXAMPLE], synthetic=True)


_SCENARIOS = [
    {"id": "delhi-withdrawal", "title": "The extension was withdrawn", "description": "The Jan 6, 2024 Delhi withdrawal retires a referenced order. It does not prove that school is open; the original extension text is not invented.",
     "date": "2024-01-08", "school_id": MAMS, "grade": 3, "activity": "regular", "known_as_of": "2024-01-06T21:00:00+05:30", "tag": "Historical source · simulated clock"},
    {"id": "delhi-primary-online", "title": "Two children, different mornings", "description": "MAMS's Jan 7 circular schedules primary online classes and senior physical classes. Compare Grade 3 and Grade 9 on Jan 8.",
     "date": "2024-01-08", "school_id": MAMS, "grade": 3, "activity": "regular", "known_as_of": "2024-01-07T21:00:00+05:30", "tag": "Historical source · simulated clock"},
    {"id": "delhi-start-bound", "title": "Not before nine is not at nine", "description": "The Jan 14, 2024 official order permits no start before 09:00. That bound does not announce a school's exact reporting time.",
     "date": "2024-01-15", "school_id": MAMS, "grade": 3, "activity": "regular", "known_as_of": "2024-01-14T21:00:00+05:30", "tag": "Historical source · simulated clock"},
    {"id": "timing-conflict", "title": "Eight o'clock conflicts with the new limit", "description": "Synthetic case inspired by the historical timing change. A hypothetical school's 08:00 instruction conflicts with an authority's 09:00 minimum; no actual MAMS conflict is claimed.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 9, "activity": "regular", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
    {"id": "exam-exception", "title": "A break does not cancel this exam", "description": "Synthetic example: regular classes are closed, but an explicit Grade 10/12 exam instruction remains in force. Switch the activity to compare.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 10, "activity": "exam", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
    {"id": "partial-replacement", "title": "Change the time, keep the attendance rule", "description": "A synthetic school correction explicitly replaces only its own earlier time rule. Physical attendance is retained; the old 08:00 time is retired.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 9, "activity": "regular", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
    {"id": "stale-source", "title": "Yesterday's certainty has expired", "description": "Synthetic source checks are older than their two-hour freshness limit. A reviewed timetable cannot be presented as currently confirmed.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 9, "activity": "regular", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
    {"id": "unreviewed-update", "title": "A new notice is waiting for review", "description": "A synthetic update arrives after an earlier approval. The application withholds an actionable decision until the new evidence is reviewed.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 9, "activity": "regular", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
    {"id": "source-outage", "title": "A failed check is visible", "description": "Synthetic outage: the last success was recent, but the latest check failed. The old timetable is not labelled current.",
     "date": "2026-01-12", "school_id": EXAMPLE, "grade": 9, "activity": "regular", "known_as_of": "2026-01-11T21:00:00+05:30", "tag": "Synthetic stress test"},
]


def get_scenarios() -> list[dict]:
    return deepcopy(_SCENARIOS)


def get_replay_bundle(scenario_id: str) -> dict:
    scenario = next((item for item in _SCENARIOS if item["id"] == scenario_id), None)
    if scenario is None:
        raise KeyError(f"Unknown replay scenario: {scenario_id}")
    scenario = deepcopy(scenario)
    synthetic = scenario["school_id"] == EXAMPLE
    sources = _fresh_sources(scenario["known_as_of"], synthetic)
    if scenario_id == "delhi-withdrawal":
        notices = _withdrawal_notices()
    elif scenario_id == "delhi-primary-online":
        notices = _jan7_notices()
    elif scenario_id == "delhi-start-bound":
        notices = [*_jan7_notices(), _jan14_notice()]
    else:
        notices = [_synthetic_base()]
        if scenario_id == "timing-conflict":
            evidence = _evidence(DEMO_AUTHORITY, "sample-bound-document", "https://example.invalid/sample-bound.pdf",
                                 "Synthetic example: physical classes must not start before 09:00.")
            notices.append(_notice("sample-bound", DEMO_AUTHORITY, "sample-bound-document", "Synthetic authority start restriction",
                                   "SAMPLE/BOUND", "2026-01-11", "2026-01-12", "2026-01-16", "2026-01-11T18:00:00+05:30",
                                   [_rule("sample-earliest", "earliest_start", "09:00", evidence)], synthetic=True))
        elif scenario_id == "exam-exception":
            evidence = _evidence(DEMO_SCHOOL, "sample-exam-document", "https://example.invalid/sample-exam.pdf",
                                 "Synthetic example: regular classes are closed; Grade 10 and 12 exams continue in person at 10:00.")
            notices = [_notice("sample-exam", DEMO_SCHOOL, "sample-exam-document", "Synthetic exam exception",
                               "SAMPLE/EXAM", "2026-01-11", "2026-01-12", "2026-01-12", "2026-01-11T18:00:00+05:30",
                               [_rule("sample-regular-closed", "attendance", "closed", evidence),
                                _rule("sample-exam-mode", "attendance", "physical", evidence, [10, 12], ["exam"]),
                                _rule("sample-exam-scheduled", "exam", "scheduled", evidence, [10, 12], ["exam"]),
                                _rule("sample-exam-time", "start_time", "10:00", evidence, [10, 12], ["exam"])],
                               [EXAMPLE], synthetic=True)]
        elif scenario_id == "partial-replacement":
            evidence = _evidence(DEMO_SCHOOL, "sample-correction-document", "https://example.invalid/sample-correction.pdf",
                                 "Synthetic correction: replace the previous start time with 09:00. Other instructions remain.")
            notices.append(_notice("sample-correction", DEMO_SCHOOL, "sample-correction-document", "Synthetic partial time correction",
                                   "SAMPLE/CORRECTION", "2026-01-11", "2026-01-12", "2026-01-16", "2026-01-11T18:00:00+05:30",
                                   [_rule("sample-new-time", "start_time", "09:00", evidence)], [EXAMPLE], synthetic=True,
                                   relations=[{"kind": "supersedes", "target_notice_id": "sample-school-hours",
                                               "rule_ids": ["sample-start"], "evidence": [evidence]}]))
        elif scenario_id == "stale-source":
            old = (datetime.fromisoformat(scenario["known_as_of"]) - timedelta(hours=4)).isoformat()
            for source in sources:
                source.update(last_success_at=old, last_checked_at=old)
        elif scenario_id == "unreviewed-update":
            pending = _synthetic_base("sample-pending-change", "09:00")
            pending.update(review_status="pending", reviewed_at=None,
                           issued_at="2026-01-11T19:00:00+05:30", observed_at="2026-01-11T20:00:00+05:30")
            notices.append(pending)
            next(source for source in sources if source["id"] == DEMO_SCHOOL)["pending_review"] = True
        elif scenario_id == "source-outage":
            source = next(source for source in sources if source["id"] == DEMO_SCHOOL)
            source.update(status="error", last_checked_at=scenario["known_as_of"], last_error="Synthetic network timeout.")
    return {"school_id": scenario["school_id"], "grade": scenario["grade"], "date": scenario["date"],
            "activity": scenario["activity"], "known_as_of": scenario["known_as_of"],
            "notices": deepcopy(notices), "sources": deepcopy(sources)}
