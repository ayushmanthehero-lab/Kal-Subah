"""Pure, deterministic resolution of reviewed instructions.

This module performs no network calls and asks no language model to decide what
a child should do. Publication order is not precedence. Explicit relationships
retire instructions; compatible restrictions intersect; contradictions abstain.
The caller supplies an immutable historical snapshot for replay.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable

from .models import (
    Coverage, CoverageSource, Decision, DecisionRequest, Evidence, ExcludedNotice,
    Notice, NoticeRelation, Reason, Rule, School, Source,
)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("the resolution clock must carry a timezone")
    return value.astimezone(timezone.utc)


def _same_location(a: object, b: object) -> bool:
    return all(getattr(a, key).strip().casefold() == getattr(b, key).strip().casefold()
               for key in ("district", "state"))


def _scope_matches(notice: Notice, school: School) -> bool:
    return _same_location(notice, school) and (not notice.school_ids or school.id in notice.school_ids)


def _in_period(notice: Notice, request: DecisionRequest) -> bool:
    return (notice.effective_from <= request.date
            and (notice.effective_to is None or request.date <= notice.effective_to))


def _rule_matches(rule: Rule, request: DecisionRequest) -> bool:
    return (request.grade in rule.grades and request.activity in rule.activities
            and (rule.school_ids is None or request.school_id in rule.school_ids)
            and (rule.weekdays is None or request.date.weekday() in rule.weekdays))


def _could_affect(notice: Notice, request: DecisionRequest) -> bool:
    # A pending, unparsed document cannot be declared harmless just because the
    # draft extractor has not populated rules yet.
    return bool(not notice.rules or notice.relations or any(_rule_matches(r, request) for r in notice.rules))


def _known(notice: Notice, clock: datetime) -> bool:
    return (notice.issued_at <= clock and notice.observed_at <= clock
            and (notice.reviewed_at is None or notice.reviewed_at <= clock))


def _dedup_records(records: Iterable) -> tuple[dict, set[str]]:
    grouped: dict[str, dict[str, object]] = defaultdict(dict)
    for record in records:
        encoding = json.dumps(record.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        grouped[record.id][encoding] = record
    duplicates = {key for key, versions in grouped.items() if len(versions) > 1}
    return ({key: next(iter(versions.values())) for key, versions in grouped.items()
             if len(versions) == 1}, duplicates)


def _dedup_evidence(evidence: Iterable[Evidence]) -> list[Evidence]:
    indexed = {}
    for item in evidence:
        key = (item.source_id, item.document_id, item.url, item.page, item.quote)
        indexed[key] = item
    return [indexed[key] for key in sorted(indexed)]


def _source_coverage(school: School, sources: list[Source], clock: datetime
                     ) -> tuple[Coverage, datetime | None, list[Reason], dict[str, Source]]:
    registry, duplicate_ids = _dedup_records(sources)
    rows: list[CoverageSource] = []
    reasons: list[Reason] = []
    incomplete = False
    stale = False
    valid_sources: dict[str, Source] = {}
    verified_times: list[datetime] = []
    if not school.source_ids:
        incomplete = True
        reasons.append(Reason(code="no_registered_sources",
                              message="No sources are explicitly registered for this school. No timetable is assumed."))
    for source_id in sorted(school.source_ids):
        source = registry.get(source_id)
        if source is None:
            incomplete = True
            issue = "duplicate_source_id" if source_id in duplicate_ids else "missing_registered_source"
            rows.append(CoverageSource(id=source_id, name=source_id, status="missing", issue=issue))
            reasons.append(Reason(code=issue, message=f"Registered source {source_id} has no unambiguous source record."))
            continue
        in_scope = (_same_location(source, school)
                    and (source.kind == "authority" or source.school_id == school.id))
        if not in_scope:
            incomplete = True
            rows.append(CoverageSource(id=source.id, name=source.name, url=source.url,
                                       kind=source.kind, status="invalid_scope", issue="source_scope_mismatch"))
            reasons.append(Reason(code="source_scope_mismatch",
                                  message=f"The registered scope of {source.name} does not match this school."))
            continue
        valid_sources[source.id] = source
        # Metadata from after a replay cutoff is not a historical success.
        success = source.last_success_at if source.last_success_at and source.last_success_at <= clock else None
        checked = source.last_checked_at if source.last_checked_at and source.last_checked_at <= clock else None
        age = round(max(0.0, (clock - success).total_seconds() / 60), 2) if success else None
        issue: str | None = None
        visible_status = source.status
        future_metadata = bool((source.last_checked_at and source.last_checked_at > clock)
                               or (source.last_success_at and source.last_success_at > clock)
                               or (source.coverage_reviewed_at and source.coverage_reviewed_at > clock))
        if future_metadata:
            issue = "source_metadata_after_clock"
            visible_status = "unconfigured"
            incomplete = True
        elif source.status == "unconfigured" or not source.allowed_hosts:
            issue = "source_unconfigured"
            incomplete = True
        elif source.pending_review or source.coverage_review_required:
            issue = "source_pending_review"
            incomplete = True
        elif source.status == "changed":
            issue = "source_changed"
            incomplete = True
        elif success is None or checked is None:
            issue = "source_never_verified"
            incomplete = True
        elif checked < success:
            issue = "source_inconsistent_clock"
            incomplete = True
        elif source.status == "error":
            issue = "source_unreachable"
            stale = True
        elif (clock - success).total_seconds() > source.max_age_minutes * 60:
            issue = "source_stale"
            stale = True
        if success is not None:
            verified_times.append(success)
        rows.append(CoverageSource(
            id=source.id, name=source.name, url=source.url, kind=source.kind,
            status=visible_status, last_success_at=success, last_checked_at=checked,
            max_age_minutes=source.max_age_minutes, age_minutes=age,
            pending_review=False if future_metadata else (source.pending_review or source.coverage_review_required),
            fresh=issue is None, issue=issue, coverage_note=source.coverage_note,
        ))
        if issue:
            descriptions = {
                "source_metadata_after_clock": "has no usable health snapshot at this historical cutoff",
                "source_unconfigured": "has not been configured for monitoring",
                "source_pending_review": "has updates awaiting human review",
                "source_changed": "changed and needs a new review",
                "source_never_verified": "has no complete successful check",
                "source_inconsistent_clock": "has inconsistent check timestamps",
                "source_unreachable": "could not be checked successfully",
                "source_stale": "has exceeded its freshness window",
            }
            reasons.append(Reason(code=issue, message=f"{source.name} {descriptions[issue]}."))
    status = "incomplete" if incomplete else "stale" if stale else "fresh"
    last_verified = min(verified_times) if school.source_ids and len(verified_times) == len(school.source_ids) else None
    note = ("Coverage is limited to the explicitly registered sources shown here. "
            "It does not establish that every internet notice or private school message has been found.")
    return Coverage(status=status, sources=rows, note=note), last_verified, reasons, valid_sources


def _cycle_nodes(edges: dict[str, set[str]]) -> set[str]:
    """Find nodes participating in a reference cycle without recursive traversal."""
    cycles: set[str] = set()
    completed: set[str] = set()
    for start in sorted(edges):
        if start in completed:
            continue
        path: list[str] = []
        position: dict[str, int] = {}
        stack = [(start, iter(sorted(edges.get(start, ()))))]
        position[start] = 0
        path.append(start)
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                stack.pop()
                completed.add(node)
                position.pop(node, None)
                path.pop()
            elif child in position:
                cycles.update(path[position[child]:])
            elif child not in completed:
                position[child] = len(path)
                path.append(child)
                stack.append((child, iter(sorted(edges.get(child, ())))))
    return cycles


def resolve_decision(request: DecisionRequest, school: School, notices: list[Notice],
                     sources: list[Source], now: datetime | None = None) -> Decision:
    """Resolve exactly one school/grade/date/activity without modifying inputs.

    In replay mode known_as_of is mandatory at this boundary. The API must load
    the scenario's fixed cutoff instead of trusting an arbitrary client cutoff.
    Runtime now is solely a guard against replaying an as-yet-future clock.
    """
    if request.school_id != school.id:
        raise ValueError("the requested school and supplied school record differ")
    runtime_clock = _utc(now or datetime.now(timezone.utc))
    if request.mode == "replay":
        if request.known_as_of is None:
            raise ValueError("replay requires its scenario's frozen known_as_of timestamp")
        clock = _utc(request.known_as_of)
        if clock > runtime_clock:
            raise ValueError("a replay cutoff cannot be in the future")
    else:
        clock = runtime_clock

    coverage, last_verified, reasons, registry = _source_coverage(school, sources, clock)
    # Completely omit future notices, including their IDs, titles and evidence.
    # Otherwise the excluded list itself becomes a historical information leak.
    known_notices = [n for n in notices if _known(n, clock)]
    by_id, duplicate_ids = _dedup_records(known_notices)
    excluded: dict[str, str] = {}
    blocking = False
    approved: dict[str, Notice] = {}
    changed_history: dict[str, Notice] = {}
    evidence: list[Evidence] = []

    for duplicate_id in sorted(duplicate_ids):
        versions = [n for n in known_notices if n.id == duplicate_id]
        if any(n.source_id in school.source_ids and _scope_matches(n, school)
               and _in_period(n, request) and _could_affect(n, request) for n in versions):
            blocking = True
            reasons.append(Reason(code="duplicate_notice_id", notice_ids=[duplicate_id],
                                  message="Different records share one notice ID; their history needs review."))
        excluded[duplicate_id] = "Ambiguous duplicate notice ID."

    for notice in sorted(by_id.values(), key=lambda n: n.id):
        if notice.source_id not in registry:
            excluded[notice.id] = "Source is not explicitly registered with a matching scope for this school."
            continue
        if not _scope_matches(notice, school):
            excluded[notice.id] = "Notice belongs to another school, district or state."
            continue
        if not _in_period(notice, request):
            excluded[notice.id] = "Notice is outside the requested effective date."
            continue
        source = registry[notice.source_id]
        if source.kind == "school" and notice.school_ids != [source.school_id]:
            if _could_affect(notice, request):
                blocking = True
                reasons.append(Reason(code="issuer_scope_mismatch", notice_ids=[notice.id],
                                      message="A school-issued notice attempts to cover an unverified school scope."))
            excluded[notice.id] = "The issuing school does not own this notice's scope."
            continue
        if notice.review_status != "approved":
            excluded[notice.id] = f"Notice is {notice.review_status}, not approved."
            if notice.review_status == "pending" and _could_affect(notice, request):
                blocking = True
                reasons.append(Reason(code="notice_pending_review", notice_ids=[notice.id],
                                      message="A potentially applicable notice is awaiting human review."))
            continue
        if notice.integrity_status != "current":
            excluded[notice.id] = "The source document changed after approval."
            # The immutable approved bytes are still valid historical evidence
            # for an explicit retirement. They cannot independently confirm a
            # current instruction. Defer the blocker until retirements resolve.
            changed_history[notice.id] = notice
            continue
        approved[notice.id] = notice

    relations: list[tuple[Notice, NoticeRelation, Notice]] = []
    edges: dict[str, set[str]] = defaultdict(set)
    history = {**approved, **changed_history}
    for notice in sorted(history.values(), key=lambda n: n.id):
        for relation in notice.relations:
            target = by_id.get(relation.target_notice_id)
            issue = None
            if target is None:
                issue = "The explicitly referenced earlier notice is unavailable at this cutoff."
            elif not _scope_matches(target, school) or not _in_period(target, request):
                # The relation may legitimately change another date/school, but
                # has no effect on this request.
                continue
            elif target.rules and not target.relations and not any(_rule_matches(rule, request) for rule in target.rules):
                # Known instructions for a different grade/activity are not an
                # unresolved decision for this child.
                continue
            elif target.source_id != notice.source_id or not _same_location(target, notice):
                issue = "A notice cannot withdraw or supersede instructions issued by a different source or jurisdiction."
            elif target.review_status != "approved":
                issue = "The referenced notice is not an approved historical record."
            elif target.issued_at > notice.issued_at:
                issue = "The relationship points to a notice issued later than its own publication."
            elif relation.rule_ids and not set(relation.rule_ids).issubset({r.id for r in target.rules}):
                issue = "The relationship names rule IDs that do not exist in the referenced notice."
            elif target.id not in history:
                issue = "The referenced notice does not have a valid approved issuer scope."
            if issue:
                blocking = True
                reasons.append(Reason(code="unresolved_relationship", message=issue, notice_ids=[notice.id]))
                evidence.extend(relation.evidence)
                continue
            relations.append((notice, relation, target))
            edges[notice.id].add(target.id)

    cycle_ids = _cycle_nodes(edges)
    if cycle_ids:
        blocking = True
        reasons.append(Reason(code="relationship_cycle", notice_ids=sorted(cycle_ids),
                              message="Withdrawal or replacement references form a cycle and require review."))

    retired: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    retired_controls: set[str] = set()
    controls: set[str] = set()
    for notice, relation, target in relations:
        if notice.id in cycle_ids or target.id in cycle_ids:
            continue
        matching = [rule for rule in target.rules if _rule_matches(rule, request)]
        removed = [rule for rule in matching if not relation.rule_ids or rule.id in relation.rule_ids]
        reference_only = not target.rules and (target.provenance == "reconstructed_reference" or bool(target.relations))
        if not removed and not reference_only:
            continue
        # Tombstones are monotonic: withdrawing a later withdrawal does not
        # silently resurrect the earlier rules. Restoration needs new rules.
        for rule in removed:
            retired[(target.id, rule.id)].append((notice.id, relation.kind))
        controls.add(notice.id)
        if not relation.rule_ids:
            retired_controls.add(target.id)
        evidence.extend(relation.evidence)
        evidence.extend(target.evidence)
        reasons.append(Reason(
            code="explicit_withdrawal" if relation.kind == "withdraws" else "explicit_supersession",
            notice_ids=[target.id, notice.id],
            message=(f"{notice.reference} explicitly {relation.kind} "
                     f"{'the listed rules of ' if relation.rule_ids else ''}{target.reference}. "
                     "This action does not create a replacement timetable by itself."),
        ))
        if reference_only:
            excluded[target.id] = ("Only a reconstructed reference exists; it supplies no attendance instruction."
                                   if target.provenance == "reconstructed_reference" else
                                   "This is a control-only record; withdrawing it does not automatically reinstate older rules.")
        if relation.kind == "withdraws" and target.relations:
            reasons.append(Reason(code="no_automatic_reinstatement", notice_ids=[target.id, notice.id],
                                  message="Withdrawing a withdrawal does not establish that an older timetable resumes. A reviewed replacement instruction is required."))

    for notice in changed_history.values():
        matching = [rule for rule in notice.rules if _rule_matches(rule, request)]
        fully_retired = (all((notice.id, rule.id) in retired for rule in matching)
                         if matching else notice.id in retired_controls)
        if fully_retired:
            excluded[notice.id] = "Changed historical instructions were explicitly retired by reviewed same-issuer evidence."
            reasons.append(Reason(code="changed_notice_retired", notice_ids=[notice.id],
                                  message="The changed original is retained as historical evidence; all its applicable instructions were explicitly retired."))
        elif _could_affect(notice, request):
            blocking = True
            reasons.append(Reason(code="notice_integrity_changed", notice_ids=[notice.id],
                                  message="An applicable document changed; its remaining old instructions require review or an explicit replacement."))

    active: list[tuple[Notice, Rule]] = []
    for notice in sorted(approved.values(), key=lambda n: n.id):
        matching = [rule for rule in notice.rules if _rule_matches(rule, request)]
        remaining = [rule for rule in matching if (notice.id, rule.id) not in retired]
        if remaining:
            active.extend((notice, rule) for rule in remaining)
        elif matching:
            excluded[notice.id] = "All instructions for this request were explicitly withdrawn or superseded."
        elif notice.id not in controls and notice.id not in excluded:
            excluded[notice.id] = "No approved rule covers this grade and activity."

    # A verified term timetable supplies ordinary-day facts. A dated exception
    # overrides only matching default fields; it never retires that timetable
    # permanently. Missing calendar evidence is still unknown, never "open".
    instructions = [(n, r) for n, r in active if n.notice_type != "routine"]
    explicit_fields = {r.field for _, r in instructions}
    explicit_modes = {r.value for _, r in instructions if r.field == "attendance"}
    routine_modes = {r.value for n, r in active if n.notice_type == "routine" and r.field == "attendance"}
    mode_changed = bool(explicit_modes and explicit_modes != routine_modes)
    physical_ban = any(r.field == "physical_attendance" and r.value == "prohibited" for _, r in instructions)
    retained = list(instructions)
    overridden = set()
    for notice, rule in active:
        if notice.notice_type != "routine":
            continue
        # Compatible minimum/maximum restrictions intersect. A later weaker
        # bound cannot silently discard an existing stricter restriction.
        hide = rule.field in explicit_fields and rule.field not in {"earliest_start", "latest_end"}
        if rule.field == "attendance" and physical_ban:
            hide = True
        if rule.field in {"start_time", "earliest_start", "latest_end", "online"} and (physical_ban or mode_changed or "closed" in explicit_modes):
            hide = True
        # A general reopening across a long/indefinite period does not establish
        # a special weekend class. Keep the contradiction visible unless the
        # exception names this date alone or explicitly scopes weekdays.
        if rule.field == "attendance" and rule.value == "closed" and explicit_modes & {"physical", "remote"}:
            concrete_exception = any(r.field == "attendance" and r.value in {"physical", "remote"}
                                     and (r.weekdays is not None or n.effective_from == n.effective_to == request.date)
                                     for n, r in instructions)
            if not concrete_exception:
                hide = False
        if hide:
            overridden.add(notice.id)
        else:
            retained.append((notice, rule))
    active = retained
    if overridden:
        reasons.append(Reason(code="dated_exception_to_timetable", notice_ids=sorted(overridden),
                              message="A reviewed dated instruction changes the matching parts of the normal timetable for this date. The timetable is retained for other applicable school days."))
    routine_ids = {n.id for n, _ in active if n.notice_type == "routine"}
    if routine_ids:
        reasons.append(Reason(code="verified_regular_timetable", notice_ids=sorted(routine_ids),
                              message="The school’s reviewed term timetable supplies the ordinary-day instructions for this weekday."))

    applied_ids = controls | {n.id for n, _ in active}
    for notice, rule in active:
        evidence.extend(rule.evidence or notice.evidence)
    values: dict[str, set[str]] = defaultdict(set)
    field_notices: dict[str, set[str]] = defaultdict(set)
    for notice, rule in active:
        values[rule.field].add(rule.value)
        field_notices[rule.field].add(notice.id)

    conflicts = False

    def conflict(code: str, message: str, *fields: str) -> None:
        nonlocal conflicts
        conflicts = True
        ids = sorted({n for field in fields for n in field_notices[field]})
        reasons.append(Reason(code=code, message=message, notice_ids=ids))

    for field, name in (("attendance", "attendance modes"), ("start_time", "exact start times"),
                        ("exam", "exam instructions"), ("online", "online-class instructions")):
        concrete = values[field] - {"confirm"}
        if len(concrete) > 1:
            conflict(f"conflicting_{field}",
                     f"Applicable notices give different {name}; publication date alone cannot choose between them.", field)

    def single(field: str) -> str | None:
        return next(iter(values[field])) if len(values[field]) == 1 else None

    attendance = single("attendance") or "unknown"
    start = single("start_time")
    earliest = max(values["earliest_start"]) if values["earliest_start"] else None
    latest = min(values["latest_end"]) if values["latest_end"] else None
    exam = "confirm" if "confirm" in values["exam"] else single("exam")
    online = "confirm" if "confirm" in values["online"] else single("online")

    if start and earliest and start < earliest:
        conflict("start_before_earliest", f"The stated start time {start} is earlier than the permitted {earliest} bound.",
                 "start_time", "earliest_start")
    if start and latest and start >= latest:
        conflict("start_after_end", f"The stated start time {start} leaves no time before the {latest} end bound.",
                 "start_time", "latest_end")
    if earliest and latest and earliest >= latest:
        conflict("empty_time_window", "The applicable earliest-start and latest-end restrictions leave no valid time window.",
                 "earliest_start", "latest_end")
    if "prohibited" in values["physical_attendance"] and attendance == "physical":
        conflict("physical_attendance_prohibited", "A physical-attendance instruction conflicts with an explicit prohibition on physical classes.",
                 "physical_attendance", "attendance")
    if attendance == "remote" and online == "none":
        conflict("remote_without_online", "Remote attendance conflicts with an explicit instruction that no online classes are scheduled.",
                 "attendance", "online")
    if attendance in {"closed", "physical"} and online == "scheduled":
        conflict("incompatible_online_mode", "The attendance instruction and scheduled online-class instruction disagree for the same activity.",
                 "attendance", "online")
    if request.activity == "exam" and exam == "cancelled" and attendance in {"physical", "remote"}:
        conflict("cancelled_exam_attendance", "An exam cancellation conflicts with an instruction to attend that exam.", "exam", "attendance")
    if request.activity == "exam" and exam == "scheduled" and attendance == "closed":
        conflict("scheduled_exam_closed", "A scheduled exam conflicts with a closure instruction covering that exam.", "exam", "attendance")

    if not active:
        reasons.append(Reason(code="no_applicable_instruction",
                              message="No active, approved instruction covers this school, grade, date and activity. Silence does not mean open."))
    elif attendance == "unknown":
        reasons.append(Reason(code="missing_attendance_instruction", notice_ids=sorted(applied_ids),
                              message="The evidence does not establish attendance for this activity. A time bound or ban on physical classes does not establish online attendance."))
    if "prohibited" in values["physical_attendance"]:
        reasons.append(Reason(code="physical_classes_prohibited", notice_ids=sorted(field_notices["physical_attendance"]),
                              message="Physical classes are explicitly prohibited for this grade and activity."))
    if earliest and not start and attendance != "closed":
        reasons.append(Reason(code="exact_start_not_provided", notice_ids=sorted(field_notices["earliest_start"]),
                              message=f"The notice permits a start no earlier than {earliest}; it does not announce an exact start time."))
    if exam == "confirm" or online == "confirm":
        reasons.append(Reason(code="explicit_confirmation_required", notice_ids=sorted(applied_ids),
                              message="An applicable instruction explicitly asks for confirmation of this activity."))

    if conflicts:
        status = "conflict"
    elif blocking or coverage.status == "incomplete":
        status = "unknown"
    elif coverage.status == "stale":
        status = "stale"
    elif attendance == "unknown":
        status = "unknown"
    elif exam == "confirm" or online == "confirm":
        status = "needs_confirmation"
    else:
        status = "confirmed"

    if blocking and coverage.status != "incomplete":
        coverage = coverage.model_copy(update={"status": "incomplete"})
    if request.mode == "replay":
        reasons.append(Reason(code="historical_replay", message="This is an immutable historical replay, not a current school-status report."))

    if status != "confirmed":
        # Never export a green-looking instruction alongside an unsafe status.
        # Evidence remains available to explain the last reported instruction.
        attendance, start, earliest, latest = "unknown", None, None, None
        exam = "confirm" if exam == "confirm" else None
        online = "confirm" if online == "confirm" else None
    elif attendance == "closed":
        start, earliest, latest = None, None, None

    headlines = {
        "conflict": "Instructions conflict — confirm with the school",
        "stale": "The latest status could not be verified",
        "unknown": "We cannot confirm this activity yet",
        "needs_confirmation": "This activity needs school confirmation",
    }
    if status == "confirmed":
        headline = {"physical": "Physical classes confirmed", "remote": "Online classes confirmed",
                    "closed": "No attendance for this activity"}[attendance]
        if request.activity == "exam":
            headline = {"physical": "In-person exam attendance confirmed", "remote": "Remote exam attendance confirmed",
                        "closed": "No exam attendance for this date"}[attendance]
        summaries = {
            "physical": "Reviewed notices specify physical attendance for the selected grade and activity.",
            "remote": "Reviewed notices specify remote attendance for the selected grade and activity.",
            "closed": "Reviewed notices explicitly close the selected activity for this grade and date.",
        }
        summary = summaries[attendance]
        if start:
            summary += f" The stated start time is {start} IST."
        elif earliest:
            summary += f" It cannot start before {earliest} IST; the exact start is not provided."
        elif attendance != "closed":
            summary += " An exact start time is not provided in the applicable evidence."
        if online == "optional":
            summary += " The notice also provides an optional online arrangement."
    else:
        headline = headlines[status]
        summary = {
            "conflict": "Applicable reviewed instructions disagree. Check the linked evidence and ask the school before acting.",
            "stale": "A registered source is out of date or unreachable. Older instructions cannot confirm the latest position.",
            "unknown": "Coverage or applicable reviewed evidence is incomplete. No default attendance or start time has been assumed.",
            "needs_confirmation": "The evidence explicitly requires an additional confirmation. Ask the school for the final instruction.",
        }[status]
    if request.mode == "replay":
        summary = "Historical replay. " + summary

    # Deliberately exclude source/notice IDs, wording and all clock values.
    # A new document saying the same thing is not a new action for the parent.
    semantic = {"school_id": school.id, "grade": request.grade, "date": request.date.isoformat(),
                "activity": request.activity, "mode": request.mode, "status": status,
                "attendance": attendance, "start_time": start, "earliest_start": earliest,
                "latest_end": latest, "exam": exam, "online": online}
    fingerprint = hashlib.sha256(json.dumps(semantic, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    unique_reasons = {(r.code, r.message, tuple(r.notice_ids)): r for r in reasons}
    return Decision(
        id=f"decision_{fingerprint[:24]}", school_id=school.id, school_name=school.name,
        grade=request.grade, date=request.date, activity=request.activity, mode=request.mode,
        status=status, attendance=attendance, start_time=start, earliest_start=earliest,
        latest_end=latest, exam=exam, online=online, headline=headline, summary=summary,
        reasons=[unique_reasons[key] for key in sorted(unique_reasons)],
        evidence=_dedup_evidence(evidence), applied_notice_ids=sorted(applied_ids),
        excluded_notices=[ExcludedNotice(id=key, reason=excluded[key]) for key in sorted(excluded)],
        checked_at=clock, last_verified_at=last_verified, coverage=coverage, fingerprint=fingerprint,
    )
