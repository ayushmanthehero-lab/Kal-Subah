"""Verified ordinary timetables and dated exceptions, using synthetic evidence."""
import unittest

from pydantic import ValidationError

from kal_subah.models import Notice
import test_resolver as helpers
from test_resolver import changed, notice, relation


def timetable(identifier="term", time="08:00", grades=None, **updates):
    raw = notice(identifier, [("attendance", "physical"), ("start_time", time)],
                 source="school-source", grades=grades or [3, 9]).model_dump(mode="json")
    raw.update(notice_type="routine", effective_from="2026-01-01", effective_to="2026-03-31")
    for rule in raw["rules"]:
        rule["weekdays"] = [0, 1, 2, 3, 4]
    raw.update(updates)
    return Notice.model_validate(raw)


def weekends():
    raw = notice("weekend", [("attendance", "closed")], source="school-source").model_dump(mode="json")
    raw.update(notice_type="routine", effective_from="2026-01-01", effective_to="2026-03-31")
    raw["rules"][0]["weekdays"] = [5, 6]
    return Notice.model_validate(raw)


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.base = helpers.ResolverTests()
        self.base.setUp()

    def resolve(self, notices, **request):
        return self.base.resolve(notices, request=changed(self.base.request, **request))

    def test_verified_ordinary_day_uses_calendar(self):
        result = self.resolve([timetable()])
        self.assertEqual((result.status, result.attendance, result.start_time), ("confirmed", "physical", "08:00"))
        self.assertIn("verified_regular_timetable", self.base.codes(result))

    def test_missing_weekend_evidence_remains_unknown(self):
        result = self.resolve([timetable()], date="2026-01-18")
        self.assertEqual((result.status, result.attendance), ("unknown", "unknown"))

    def test_explicit_non_teaching_weekday(self):
        result = self.resolve([timetable(), weekends()], date="2026-01-18")
        self.assertEqual((result.status, result.attendance), ("confirmed", "closed"))
        self.assertIsNone(result.start_time)

    def test_dated_holiday_overrides_then_normal_timetable_returns(self):
        closure = notice("holiday", [("attendance", "closed")], effective_to="2026-01-12")
        first = self.resolve([timetable(), closure])
        next_day = self.resolve([timetable(), closure], date="2026-01-13")
        self.assertEqual((first.attendance, first.start_time), ("closed", None))
        self.assertEqual((next_day.attendance, next_day.start_time), ("physical", "08:00"))

    def test_class_specific_exception_keeps_other_child_calendar(self):
        remote = notice("primary", [("attendance", "remote")])
        first = self.resolve([timetable(), remote])
        older = self.resolve([timetable(), remote], grade=9)
        self.assertEqual((first.attendance, first.start_time), ("remote", None))
        self.assertEqual((older.attendance, older.start_time), ("physical", "08:00"))

    def test_physical_ban_does_not_turn_baseline_into_online_class(self):
        ban = notice("ban", [("physical_attendance", "prohibited")])
        result = self.resolve([timetable(), ban])
        self.assertEqual((result.status, result.attendance), ("unknown", "unknown"))
        self.assertIsNone(result.start_time)
        self.assertIn("physical_classes_prohibited", self.base.codes(result))

    def test_time_bound_conflicts_with_unamended_normal_time(self):
        bound = notice("fog", [("earliest_start", "09:00")])
        result = self.resolve([timetable(), bound])
        self.assertEqual(result.status, "conflict")
        self.assertIsNone(result.start_time)

    def test_exact_dated_time_overrides_only_normal_time(self):
        special = notice("later", [("start_time", "09:30")], source="school-source")
        result = self.resolve([timetable(), special])
        self.assertEqual((result.status, result.attendance, result.start_time), ("confirmed", "physical", "09:30"))

    def test_reopening_cannot_borrow_remote_class_start_time(self):
        raw = timetable().model_dump(mode="json")
        raw["rules"][0]["value"] = "remote"
        remote = Notice.model_validate(raw)
        physical = notice("physical", [("attendance", "physical")])
        result = self.resolve([remote, physical])
        self.assertEqual((result.status, result.attendance), ("confirmed", "physical"))
        self.assertIsNone(result.start_time)

    def test_minimum_and_maximum_constraints_keep_strictest_bound(self):
        raw = timetable().model_dump(mode="json")
        raw["rules"][1].update(field="earliest_start", value="10:00")
        bound = notice("authority-minimum", [("earliest_start", "09:00")])
        result = self.resolve([Notice.model_validate(raw), bound])
        self.assertEqual(result.earliest_start, "10:00")
        raw["rules"][1].update(field="latest_end", value="14:00")
        latest = notice("authority-maximum", [("latest_end", "17:00")])
        result = self.resolve([Notice.model_validate(raw), latest])
        self.assertEqual(result.latest_end, "14:00")

    def test_term_expiry_does_not_invent_next_term(self):
        result = self.resolve([timetable()], date="2026-04-01")
        self.assertEqual(result.status, "unknown")

    def test_calendar_does_not_establish_exam_attendance(self):
        result = self.resolve([timetable()], activity="exam")
        self.assertEqual(result.status, "unknown")

    def test_general_reopening_does_not_invent_special_sunday_class(self):
        reopen = notice("reopen", effective_to=None)
        result = self.resolve([timetable(), weekends(), reopen], date="2026-01-18")
        self.assertEqual((result.status, result.attendance), ("conflict", "unknown"))

    def test_explicit_single_sunday_class_can_override_weekend(self):
        sunday = notice("special", [("attendance", "physical"), ("start_time", "09:00")],
                        effective_from="2026-01-18", effective_to="2026-01-18")
        result = self.resolve([timetable(), weekends(), sunday], date="2026-01-18")
        self.assertEqual((result.status, result.attendance, result.start_time), ("confirmed", "physical", "09:00"))

    def test_two_conflicting_normal_timetables_require_relationship(self):
        result = self.resolve([timetable(), timetable("other-term", time="09:00")])
        self.assertEqual(result.status, "conflict")

    def test_withdrawn_calendar_does_not_survive(self):
        control = notice("withdraw", fields=[], source="school-source", relations=[relation("withdraw", "term", source="school-source")])
        result = self.resolve([timetable(), control])
        self.assertEqual(result.status, "unknown")

    def test_routine_needs_finite_scope_and_explicit_weekdays(self):
        baseline = timetable().model_dump(mode="json")
        for change in ({"effective_to": None}, {"effective_to": "2028-01-01"}, {"school_ids": []}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Notice.model_validate({**baseline, **change})
        for days in (None, [], [True], [7], [-1], [0, 0]):
            raw = timetable().model_dump(mode="json")
            raw["rules"][0]["weekdays"] = days
            with self.subTest(days=days), self.assertRaises(ValidationError):
                Notice.model_validate(raw)
        raw = timetable().model_dump(mode="json")
        raw["rules"][0]["activities"] = ["exam"]
        with self.assertRaises(ValidationError):
            Notice.model_validate(raw)


if __name__ == "__main__":
    unittest.main()
