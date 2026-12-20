"""Meaningful domain checks: no network, AWS account, or pytest required."""

import json
import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from kal_subah.fixtures import get_replay_bundle, get_scenarios, get_schools, get_sources
from kal_subah.models import DecisionRequest, Evidence, Notice, Rule, School, Source
from kal_subah.resolver import resolve_decision


CLOCK = datetime(2026, 1, 11, 15, 30, tzinfo=timezone.utc)


def changed(model, **updates):
    data = model.model_dump(mode="json")
    data.update(updates)
    return type(model).model_validate(data)


def evidence(identifier, source="authority"):
    return {"source_id": source, "document_id": identifier + "-document",
            "url": f"https://example.invalid/{identifier}.pdf", "quote": "Synthetic evidence for unit testing.", "page": 1}


def notice(identifier="n1", fields=None, source="authority", grades=None, activities=None, **updates):
    proof = evidence(identifier, source)
    fields = [("attendance", "physical")] if fields is None else fields
    data = {"id": identifier, "title": identifier, "source_id": source,
            "document_id": identifier + "-document", "reference": identifier,
            "issued_at": CLOCK - timedelta(hours=3), "observed_at": CLOCK - timedelta(hours=2),
            "reviewed_at": CLOCK - timedelta(hours=1), "effective_from": "2026-01-12", "effective_to": "2026-01-13",
            "school_ids": ["school-a"] if source == "school-source" else [], "district": "Delhi", "state": "Delhi",
            "review_status": "approved", "provenance": "synthetic", "evidence": [proof],
            "rules": [{"id": f"{identifier}:{field}-{index}", "field": field, "value": value,
                       "grades": grades or [3], "activities": activities or ["regular"], "evidence": [proof]}
                      for index, (field, value) in enumerate(fields)], "relations": []}
    data.update(updates)
    return Notice.model_validate(data)


def relation(control_id, target_id, kind="withdraws", rule_ids=None, source="authority"):
    return {"kind": kind, "target_notice_id": target_id, "rule_ids": rule_ids or [],
            "evidence": [evidence(control_id, source)]}


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.school = School(id="school-a", name="A school", district="Delhi", state="Delhi",
                             source_ids=["authority", "school-source"])
        self.sources = [
            Source(id="authority", name="Authority", url="https://example.invalid/authority", kind="authority",
                   district="Delhi", state="Delhi", allowed_hosts=["example.invalid"], status="healthy",
                   last_success_at=CLOCK - timedelta(minutes=10), last_checked_at=CLOCK - timedelta(minutes=10)),
            Source(id="school-source", name="School", url="https://example.invalid/school", kind="school", school_id="school-a",
                   district="Delhi", state="Delhi", allowed_hosts=["example.invalid"], status="healthy",
                   last_success_at=CLOCK - timedelta(minutes=5), last_checked_at=CLOCK - timedelta(minutes=5)),
        ]
        self.request = DecisionRequest(school_id="school-a", grade=3, date="2026-01-12")

    def resolve(self, notices=None, request=None, school=None, sources=None, now=CLOCK):
        return resolve_decision(request or self.request, school or self.school,
                                notices if notices is not None else [notice()],
                                sources if sources is not None else self.sources, now=now)

    def codes(self, decision):
        return {reason.code for reason in decision.reasons}

    def test_live_empty_store_is_unknown_not_open(self):
        result = self.resolve([])
        self.assertEqual((result.status, result.attendance), ("unknown", "unknown"))
        self.assertIsNone(result.start_time)
        self.assertIn("no_applicable_instruction", self.codes(result))

    def test_unregistered_authority_is_not_a_fallback(self):
        school = changed(self.school, source_ids=[])
        result = self.resolve(school=school)
        self.assertEqual(result.status, "unknown")
        self.assertFalse(result.applied_notice_ids)
        self.assertIn("no_registered_sources", self.codes(result))

    def test_missing_one_registered_source_blocks_confirmation(self):
        result = self.resolve(sources=self.sources[:1])
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.last_verified_at)
        self.assertIn("missing_registered_source", self.codes(result))

    def test_regular_attendance_does_not_establish_an_exam(self):
        result = self.resolve(request=changed(self.request, activity="exam"))
        self.assertEqual(result.status, "unknown")
        self.assertFalse(result.applied_notice_ids)

    def test_scope_requires_grade_school_district_and_state(self):
        cases = [notice(grades=[5]), notice(school_ids=["school-b"]), notice(district="Agra"), notice(state="Punjab")]
        for candidate in cases:
            with self.subTest(candidate=candidate.model_dump()):
                result = self.resolve([candidate])
                self.assertEqual(result.status, "unknown")

    def test_rule_can_narrow_the_parent_school_scope(self):
        original = notice()
        data = original.model_dump(mode="json")
        data["rules"][0]["school_ids"] = ["school-b"]
        result = self.resolve([Notice.model_validate(data)])
        self.assertEqual(result.status, "unknown")

    def test_effective_dates_are_inclusive_and_never_default_open(self):
        candidate = notice()
        for day, expected in (("2026-01-11", "unknown"), ("2026-01-12", "confirmed"),
                              ("2026-01-13", "confirmed"), ("2026-01-14", "unknown")):
            with self.subTest(day=day):
                self.assertEqual(self.resolve([candidate], request=changed(self.request, date=day)).status, expected)

    def test_newer_publication_is_not_implicit_precedence(self):
        old = notice("old", [("attendance", "physical")])
        new = notice("new", [("attendance", "remote")], issued_at=CLOCK - timedelta(hours=1))
        result = self.resolve([old, new])
        self.assertEqual((result.status, result.attendance), ("conflict", "unknown"))
        self.assertIn("conflicting_attendance", self.codes(result))

    def test_matching_instructions_merge_and_deduplicate_evidence(self):
        result = self.resolve([notice("a"), notice("b"), notice("a")])
        self.assertEqual(result.status, "confirmed")
        self.assertEqual(result.applied_notice_ids, ["a", "b"])
        self.assertEqual(len(result.evidence), 2)

    def test_school_specific_time_cannot_override_authority_bound(self):
        authority = notice("limit", [("earliest_start", "09:00")])
        school = notice("time", [("attendance", "physical"), ("start_time", "08:00")], source="school-source")
        result = self.resolve([authority, school])
        self.assertEqual(result.status, "conflict")
        self.assertIsNone(result.start_time)
        self.assertIn("start_before_earliest", self.codes(result))

    def test_bounds_merge_by_intersection_not_by_publication_date(self):
        first = notice("first", [("attendance", "physical"), ("earliest_start", "08:00"), ("latest_end", "17:00")])
        second = notice("second", [("earliest_start", "09:00"), ("latest_end", "15:00")])
        result = self.resolve([first, second])
        self.assertEqual((result.status, result.earliest_start, result.latest_end), ("confirmed", "09:00", "15:00"))
        self.assertIsNone(result.start_time)
        self.assertIn("exact_start_not_provided", self.codes(result))

    def test_a_time_bound_alone_does_not_establish_attendance(self):
        result = self.resolve([notice(fields=[("earliest_start", "09:00")])])
        self.assertEqual((result.status, result.attendance), ("unknown", "unknown"))
        self.assertIsNone(result.start_time)

    def test_empty_or_reversed_time_window_conflicts(self):
        for end in ("09:00", "08:00"):
            with self.subTest(end=end):
                candidate = notice(fields=[("attendance", "physical"), ("earliest_start", "09:00"), ("latest_end", end)])
                self.assertEqual(self.resolve([candidate]).status, "conflict")

    def test_two_exact_start_times_conflict(self):
        result = self.resolve([notice("a", [("attendance", "physical"), ("start_time", "09:00")]),
                               notice("b", [("start_time", "09:30")])])
        self.assertEqual(result.status, "conflict")

    def test_physical_prohibition_can_coexist_with_explicit_online_classes(self):
        result = self.resolve([notice("ban", [("physical_attendance", "prohibited")]),
                               notice("online", [("attendance", "remote"), ("online", "scheduled")], source="school-source")])
        self.assertEqual((result.status, result.attendance), ("confirmed", "remote"))

    def test_physical_prohibition_alone_does_not_invent_online_classes(self):
        result = self.resolve([notice(fields=[("physical_attendance", "prohibited")])])
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.online)

    def test_physical_prohibition_conflicts_with_physical_instruction(self):
        result = self.resolve([notice("ban", [("physical_attendance", "prohibited")]), notice("open")])
        self.assertEqual(result.status, "conflict")
        self.assertIn("physical_attendance_prohibited", self.codes(result))

    def test_full_withdrawal_does_not_imply_open_or_reinstate_a_schedule(self):
        old = notice("old", [("attendance", "closed")])
        withdrawal = notice("withdrawal", [], relations=[relation("withdrawal", "old")])
        result = self.resolve([old, withdrawal])
        self.assertEqual((result.status, result.attendance), ("unknown", "unknown"))
        self.assertIn("explicit_withdrawal", self.codes(result))
        self.assertEqual(result.applied_notice_ids, ["withdrawal"])

    def test_partial_supersession_retains_unmentioned_rule(self):
        old = notice("old", [("attendance", "physical"), ("start_time", "08:00")])
        new = notice("new", [("start_time", "09:00")],
                     relations=[relation("new", "old", "supersedes", ["old:start_time-1"])])
        result = self.resolve([old, new])
        self.assertEqual((result.status, result.attendance, result.start_time), ("confirmed", "physical", "09:00"))
        self.assertEqual(result.applied_notice_ids, ["new", "old"])

    def test_missing_explicit_reference_abstains(self):
        control = notice("new", [("attendance", "physical")], relations=[relation("new", "missing")])
        result = self.resolve([control])
        self.assertEqual(result.status, "unknown")
        self.assertIn("unresolved_relationship", self.codes(result))

    def test_school_cannot_withdraw_authority_notice(self):
        old = notice("old", [("attendance", "closed")])
        control = notice("new", [], source="school-source",
                         relations=[relation("new", "old", source="school-source")])
        result = self.resolve([old, control])
        self.assertEqual(result.status, "unknown")
        self.assertIn("unresolved_relationship", self.codes(result))

    def test_unknown_partial_rule_id_cannot_retire_whole_notice(self):
        old = notice("old")
        control = notice("new", [], relations=[relation("new", "old", rule_ids=["missing-rule"])])
        result = self.resolve([old, control])
        self.assertEqual(result.status, "unknown")
        self.assertIn("old", result.applied_notice_ids)

    def test_relationship_with_older_publication_cannot_remove_later_notice(self):
        old = notice("target", issued_at=CLOCK - timedelta(hours=1))
        control = notice("control", [], relations=[relation("control", "target")])
        result = self.resolve([old, control])
        self.assertEqual(result.status, "unknown")
        self.assertIn("unresolved_relationship", self.codes(result))

    def test_relationship_to_another_grade_does_not_change_this_child(self):
        old = notice("primary", grades=[1])
        control = notice("control", [], source="school-source",
                         relations=[relation("control", "primary", source="school-source")])
        result = self.resolve([old, control, notice("grade3")])
        self.assertEqual(result.status, "confirmed")

    def test_relationship_cycles_cannot_erase_conflicting_history(self):
        a = notice("a", relations=[relation("a", "b")])
        b = notice("b", [], relations=[relation("b", "a")])
        result = self.resolve([a, b])
        self.assertEqual(result.status, "unknown")
        self.assertIn("relationship_cycle", self.codes(result))

    def test_withdrawing_a_withdrawal_does_not_silently_revive_old_rules(self):
        a = notice("a")
        b = notice("b", [], relations=[relation("b", "a")])
        c = notice("c", [], relations=[relation("c", "b")])
        result = self.resolve([a, b, c])
        self.assertEqual(result.status, "unknown")
        self.assertNotIn("a", result.applied_notice_ids)
        self.assertIn("no_automatic_reinstatement", self.codes(result))

    def test_pending_applicable_update_blocks_old_confirmation(self):
        pending = notice("pending", review_status="pending", reviewed_at=None)
        result = self.resolve([notice("old"), pending])
        self.assertEqual(result.status, "unknown")
        self.assertIn("notice_pending_review", self.codes(result))

    def test_pending_notice_for_another_grade_does_not_block(self):
        pending = notice("pending", grades=[12], review_status="pending", reviewed_at=None)
        self.assertEqual(self.resolve([notice("old"), pending]).status, "confirmed")

    def test_rejected_notice_neither_applies_nor_blocks(self):
        rejected = notice("rejected", [("attendance", "closed")], review_status="rejected")
        result = self.resolve([notice("approved"), rejected])
        self.assertEqual(result.status, "confirmed")
        self.assertNotIn("rejected", result.applied_notice_ids)

    def test_changed_document_loses_its_old_approval(self):
        result = self.resolve([notice(integrity_status="changed")])
        self.assertEqual(result.status, "unknown")
        self.assertIn("notice_integrity_changed", self.codes(result))

    def test_changed_original_can_be_fully_retired_using_preserved_history(self):
        old = notice("old", [("attendance", "physical"), ("start_time", "08:00")], integrity_status="changed")
        replacement = notice("replacement", [("attendance", "physical"), ("start_time", "09:00")],
                             relations=[relation("replacement", "old", "supersedes")])
        result = self.resolve([old, replacement])
        self.assertEqual((result.status, result.attendance, result.start_time), ("confirmed", "physical", "09:00"))
        self.assertNotIn("notice_integrity_changed", self.codes(result))
        self.assertIn("changed_notice_retired", self.codes(result))
        self.assertNotIn("old", result.applied_notice_ids)

    def test_partial_replacement_of_changed_original_leaves_unreviewed_rules_blocked(self):
        old = notice("old", [("attendance", "physical"), ("start_time", "08:00")], integrity_status="changed")
        replacement = notice("replacement", [("start_time", "09:00")],
                             relations=[relation("replacement", "old", "supersedes", ["old:start_time-1"])])
        result = self.resolve([old, replacement])
        self.assertEqual(result.status, "unknown")
        self.assertIn("notice_integrity_changed", self.codes(result))

    def test_separate_explicit_replacements_can_retire_all_changed_rules(self):
        old = notice("old", [("attendance", "physical"), ("start_time", "08:00")], integrity_status="changed")
        time = notice("time", [("start_time", "09:00")],
                      relations=[relation("time", "old", "supersedes", ["old:start_time-1"])])
        attendance = notice("mode", [("attendance", "physical")],
                            relations=[relation("mode", "old", "supersedes", ["old:attendance-0"])])
        result = self.resolve([old, time, attendance])
        self.assertEqual((result.status, result.start_time), ("confirmed", "09:00"))

    def test_invalid_issuer_cannot_clear_a_changed_original_blocker(self):
        old = notice("old", integrity_status="changed")
        illegal = notice("illegal", [], source="school-source",
                         relations=[relation("illegal", "old", "supersedes", source="school-source")])
        result = self.resolve([old, illegal])
        self.assertEqual(result.status, "unknown")
        self.assertIn("notice_integrity_changed", self.codes(result))
        self.assertIn("unresolved_relationship", self.codes(result))

    def test_retiring_a_changed_control_record_never_revives_older_rules(self):
        old = notice("old", [("attendance", "physical")])
        withdrawal = notice("withdrawal", [], integrity_status="changed",
                            relations=[relation("withdrawal", "old")])
        replacement = notice("replacement", [("attendance", "closed")],
                             relations=[relation("replacement", "withdrawal")])
        result = self.resolve([old, withdrawal, replacement])
        self.assertEqual((result.status, result.attendance), ("confirmed", "closed"))
        self.assertNotIn("old", result.applied_notice_ids)

    def test_future_issue_observation_and_review_are_all_excluded_without_leaks(self):
        replay = changed(self.request, mode="replay", scenario_id="unit-test", known_as_of=CLOCK)
        for field in ("issued_at", "observed_at", "reviewed_at"):
            with self.subTest(field=field):
                secret = notice("FUTURE_SECRET", [("attendance", "closed")], **{field: CLOCK + timedelta(seconds=1)})
                result = self.resolve([notice("known"), secret], request=replay)
                self.assertEqual(result.status, "confirmed")
                self.assertNotIn("FUTURE_SECRET", result.model_dump_json())

    def test_future_withdrawal_does_not_rewrite_the_past(self):
        replay = changed(self.request, mode="replay", scenario_id="unit-test", known_as_of=CLOCK)
        later = notice("later", [], observed_at=CLOCK + timedelta(seconds=1), reviewed_at=None,
                       relations=[relation("later", "old")])
        result = self.resolve([notice("old"), later], request=replay)
        self.assertEqual(result.status, "confirmed")
        self.assertNotIn("later", result.model_dump_json())

    def test_replay_health_after_the_cutoff_is_not_historical_freshness(self):
        replay = changed(self.request, mode="replay", scenario_id="unit-test", known_as_of=CLOCK)
        sources = [changed(s, last_success_at=CLOCK + timedelta(seconds=1), last_checked_at=CLOCK + timedelta(seconds=1))
                   for s in self.sources]
        result = self.resolve(request=replay, sources=sources)
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.coverage.sources[0].last_success_at)
        self.assertIn("source_metadata_after_clock", self.codes(result))

    def test_replay_clock_is_frozen_not_wall_clock(self):
        replay = changed(self.request, mode="replay", scenario_id="unit-test", known_as_of=CLOCK)
        first = self.resolve(request=replay, now=CLOCK + timedelta(days=1))
        second = self.resolve(request=replay, now=CLOCK + timedelta(days=100))
        self.assertEqual(first.model_dump(), second.model_dump())

    def test_freshness_uses_success_not_a_recent_failed_or_attempted_check(self):
        sources = [changed(s, last_success_at=CLOCK - timedelta(hours=3), last_checked_at=CLOCK) for s in self.sources]
        result = self.resolve(sources=sources)
        self.assertEqual((result.status, result.attendance), ("stale", "unknown"))
        self.assertIsNone(result.start_time)

    def test_freshness_boundary_is_exact(self):
        sources = [changed(s, last_success_at=CLOCK - timedelta(hours=2), last_checked_at=CLOCK - timedelta(hours=2))
                   for s in self.sources]
        self.assertEqual(self.resolve(sources=sources).status, "confirmed")
        self.assertEqual(self.resolve(sources=sources, now=CLOCK + timedelta(microseconds=1)).status, "stale")

    def test_outage_is_visible_even_if_last_success_was_recent(self):
        sources = [changed(self.sources[0], status="error", last_checked_at=CLOCK), self.sources[1]]
        result = self.resolve(sources=sources)
        self.assertEqual(result.status, "stale")
        self.assertIn("source_unreachable", self.codes(result))

    def test_pending_source_and_unreviewed_coverage_are_fail_closed(self):
        for field in ("pending_review", "coverage_review_required"):
            with self.subTest(field=field):
                result = self.resolve(sources=[changed(self.sources[0], **{field: True}), self.sources[1]])
                self.assertEqual(result.status, "unknown")
                self.assertIn("source_pending_review", self.codes(result))

    def test_last_verified_is_the_oldest_required_source_success(self):
        self.assertEqual(self.resolve().last_verified_at, CLOCK - timedelta(minutes=10))

    def test_inconsistent_source_clocks_do_not_confirm(self):
        source = changed(self.sources[0], last_checked_at=CLOCK - timedelta(hours=1))
        self.assertEqual(self.resolve(sources=[source, self.sources[1]]).status, "unknown")

    def test_duplicate_notice_id_with_different_content_is_not_last_write_wins(self):
        result = self.resolve([notice("same"), notice("same", [("attendance", "closed")])])
        self.assertEqual(result.status, "unknown")
        self.assertIn("duplicate_notice_id", self.codes(result))

    def test_duplicate_source_record_is_not_last_write_wins(self):
        result = self.resolve(sources=[*self.sources, changed(self.sources[0], status="error")])
        self.assertEqual(result.status, "unknown")
        self.assertIn("duplicate_source_id", self.codes(result))

    def test_school_source_cannot_publish_district_wide_rules(self):
        illegal = notice("school-wide", source="school-source", school_ids=[])
        result = self.resolve([illegal])
        self.assertEqual(result.status, "unknown")
        self.assertIn("issuer_scope_mismatch", self.codes(result))

    def test_explicit_confirmation_is_not_shown_as_confirmed(self):
        request = changed(self.request, activity="exam")
        candidate = notice(fields=[("attendance", "physical"), ("exam", "confirm")], activities=["exam"])
        result = self.resolve([candidate], request=request)
        self.assertEqual((result.status, result.attendance, result.exam), ("needs_confirmation", "unknown", "confirm"))

    def test_exam_cancellation_conflicts_with_exam_attendance(self):
        request = changed(self.request, activity="exam")
        candidate = notice(fields=[("attendance", "physical"), ("exam", "cancelled")], activities=["exam"])
        self.assertEqual(self.resolve([candidate], request=request).status, "conflict")

    def test_incompatible_online_modes_conflict(self):
        cases = [[("attendance", "remote"), ("online", "none")],
                 [("attendance", "closed"), ("online", "scheduled")]]
        for fields in cases:
            with self.subTest(fields=fields):
                self.assertEqual(self.resolve([notice(fields=fields)]).status, "conflict")

    def test_fingerprint_ignores_poll_times_and_equivalent_replacement_evidence(self):
        first = self.resolve([notice("old")])
        later_sources = [changed(s, last_success_at=CLOCK, last_checked_at=CLOCK) for s in self.sources]
        second = self.resolve([notice("new")], sources=later_sources, now=CLOCK + timedelta(minutes=1))
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertNotEqual(first.checked_at, second.checked_at)
        self.assertNotEqual(first.evidence, second.evidence)

    def test_fingerprint_changes_for_action_or_reliability_change(self):
        first = self.resolve([notice(fields=[("attendance", "physical"), ("start_time", "08:00")])])
        later = self.resolve([notice(fields=[("attendance", "physical"), ("start_time", "09:00")])])
        stale = self.resolve(now=CLOCK + timedelta(hours=3))
        self.assertNotEqual(first.fingerprint, later.fingerprint)
        self.assertNotEqual(first.fingerprint, stale.fingerprint)

    def test_order_of_inputs_does_not_change_the_decision(self):
        notices = [notice("a"), notice("b", [("earliest_start", "09:00")])]
        first = self.resolve(notices)
        second = self.resolve(list(reversed(notices)), sources=list(reversed(self.sources)))
        self.assertEqual(first.model_dump(), second.model_dump())

    def test_resolver_does_not_mutate_its_input_records(self):
        notices = [notice()]
        before = [model.model_dump() for model in [self.request, self.school, *notices, *self.sources]]
        self.resolve(notices)
        after = [model.model_dump() for model in [self.request, self.school, *notices, *self.sources]]
        self.assertEqual(before, after)

    def test_incompatible_school_or_clocks_are_rejected(self):
        with self.assertRaises(ValueError):
            self.resolve(request=changed(self.request, school_id="another"))
        with self.assertRaises(ValueError):
            self.resolve(now=CLOCK.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            self.resolve(request=changed(self.request, mode="replay"))
        with self.assertRaises(ValueError):
            self.resolve(request=changed(self.request, mode="replay", known_as_of=CLOCK + timedelta(seconds=1)))


class ModelValidationTests(unittest.TestCase):
    def test_grades_are_strict_and_zero_is_not_a_class(self):
        for grade in (True, "3", 0, 13, -3):
            with self.subTest(grade=grade), self.assertRaises(ValidationError):
                DecisionRequest(school_id="school-a", grade=grade, date="2026-01-12")

    def test_dates_and_timestamps_cannot_be_ambiguous_or_numeric(self):
        for date in ("2026-01-12T00:00:00", 1768176000, datetime(2026, 1, 12)):
            with self.subTest(date=date), self.assertRaises(ValidationError):
                DecisionRequest(school_id="school-a", grade=3, date=date)
        with self.assertRaises(ValidationError):
            notice(issued_at="2026-01-10T10:00:00")
        with self.assertRaises(ValidationError):
            notice(observed_at=1768176000)

    def test_rule_requires_explicit_nonempty_scope_and_valid_time(self):
        base = {"id": "r", "field": "start_time", "value": "09:00", "grades": [3], "activities": ["regular"]}
        for update in ({"grades": []}, {"activities": []}, {"grades": [3, 3]}, {"value": "9 AM"}, {"value": "24:00"}, {"value": "09:60"}):
            with self.subTest(update=update), self.assertRaises(ValidationError):
                Rule.model_validate({**base, **update})

    def test_unknown_instruction_or_rule_fields_are_rejected(self):
        with self.assertRaises(ValidationError):
            Rule(id="r", field="attendance", value="probably-open", grades=[3], activities=["regular"])
        with self.assertRaises(ValidationError):
            Rule(id="r", field="attendance", value="physical", grades=[3], activities=["regular"], guess=True)

    def test_approved_relations_need_evidence_and_cannot_target_themselves(self):
        with self.assertRaises(ValidationError):
            notice("a", relations=[{"kind": "withdraws", "target_notice_id": "b", "evidence": []}])
        with self.assertRaises(ValidationError):
            notice("a", relations=[relation("a", "a")])

    def test_evidence_must_belong_to_its_own_document_and_source(self):
        with self.assertRaises(ValidationError):
            notice("a", evidence=[evidence("b")])
        with self.assertRaises(ValidationError):
            notice("a", evidence=[evidence("a", "unrelated")])

    def test_no_widened_rule_scope_or_inverted_notice_date_range(self):
        candidate = notice("a", school_ids=["school-a"])
        data = candidate.model_dump(mode="json")
        data["rules"][0]["school_ids"] = ["school-b"]
        with self.assertRaises(ValidationError):
            Notice.model_validate(data)
        with self.assertRaises(ValidationError):
            notice(effective_to="2026-01-11")

    def test_live_requests_cannot_select_a_historical_clock(self):
        for updates in ({"known_as_of": CLOCK}, {"scenario_id": "replay"}):
            with self.subTest(updates=updates), self.assertRaises(ValidationError):
                DecisionRequest(school_id="school-a", grade=3, date="2026-01-12", **updates)

    def test_source_operational_fields_survive_serialization_and_keywords_are_literal(self):
        source = Source(id="s", name="S", url="https://example.invalid/", kind="authority", district="Delhi", state="Delhi",
                        allowed_hosts=["EXAMPLE.INVALID"], monitor_enabled=True, known_links=["https://example.invalid/a.pdf"],
                        coverage_review_required=True, coverage_reviewed_by="reviewer", coverage_reviewed_at=CLOCK,
                        listing_sha256="abc", last_error="failure", link_pattern=".pdf|circular")
        output = source.model_dump(mode="json")
        self.assertTrue(output["monitor_enabled"])
        self.assertTrue(output["coverage_review_required"])
        self.assertEqual(output["known_links"], ["https://example.invalid/a.pdf"])
        self.assertEqual(output["allowed_hosts"], ["example.invalid"])
        for pattern in ("", "a||b", "a" * 81, "|".join(["a"] * 31)):
            with self.subTest(pattern=pattern), self.assertRaises(ValidationError):
                changed(source, link_pattern=pattern)


class FixtureTests(unittest.TestCase):
    def resolve_fixture(self, identifier, **request_updates):
        bundle = get_replay_bundle(identifier)
        school = School.model_validate(next(s for s in get_schools() if s["id"] == bundle["school_id"]))
        request = DecisionRequest.model_validate({**{key: bundle[key] for key in ("school_id", "grade", "date", "activity", "known_as_of")},
                                                 "mode": "replay", "scenario_id": identifier, **request_updates})
        return resolve_decision(request, school, [Notice.model_validate(n) for n in bundle["notices"]],
                                [Source.model_validate(s) for s in bundle["sources"]],
                                now=datetime(2026, 12, 14, tzinfo=timezone.utc))

    def test_every_scenario_is_valid_and_has_the_expected_fail_safe_outcome(self):
        expected = {"delhi-withdrawal": ("unknown", "unknown"), "delhi-primary-online": ("confirmed", "remote"),
                    "delhi-start-bound": ("confirmed", "physical"), "timing-conflict": ("conflict", "unknown"),
                    "exam-exception": ("confirmed", "physical"), "partial-replacement": ("confirmed", "physical"),
                    "stale-source": ("stale", "unknown"), "unreviewed-update": ("unknown", "unknown"),
                    "source-outage": ("stale", "unknown")}
        self.assertEqual(set(expected), {s["id"] for s in get_scenarios()})
        for scenario_id, outcome in expected.items():
            with self.subTest(scenario_id=scenario_id):
                result = self.resolve_fixture(scenario_id)
                self.assertEqual((result.status, result.attendance), outcome)

    def test_two_children_and_activity_exceptions_resolve_differently(self):
        primary = self.resolve_fixture("delhi-primary-online", grade=3)
        senior = self.resolve_fixture("delhi-primary-online", grade=9)
        self.assertEqual((primary.attendance, senior.attendance, senior.start_time), ("remote", "physical", "08:00"))
        regular = self.resolve_fixture("exam-exception", activity="regular")
        exam = self.resolve_fixture("exam-exception", activity="exam")
        self.assertEqual((regular.attendance, exam.attendance), ("closed", "physical"))
        self.assertEqual(self.resolve_fixture("exam-exception", grade=3, activity="exam").status, "unknown")

    def test_live_seed_has_no_historical_health_or_notices(self):
        for source in get_sources():
            self.assertEqual(source["status"], "unconfigured")
            self.assertIsNone(source["last_success_at"])
            self.assertIsNone(source["last_checked_at"])
            self.assertFalse(source["monitor_enabled"])

    def test_replay_getters_cannot_mutate_the_next_call(self):
        first = get_replay_bundle("delhi-primary-online")
        before = json.dumps(first, sort_keys=True)
        first["notices"][0]["title"] = "tampered"
        first["sources"].clear()
        self.assertEqual(json.dumps(get_replay_bundle("delhi-primary-online"), sort_keys=True), before)
        with self.assertRaises(KeyError):
            get_replay_bundle("does-not-exist")


if __name__ == "__main__":
    unittest.main()
