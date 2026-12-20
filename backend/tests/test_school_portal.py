"""School portal authorization, upload and complete review-path checks.

All schools, documents and people here are synthetic test fixtures. The tests
exercise the real SQLite service and resolver; they make no external requests.
They also run with ``python -m unittest discover -s backend/tests
-p test_school_portal.py`` when pytest is unavailable.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from pypdf import PdfWriter

from kal_subah.acquisition import Download
from kal_subah.repository import ConflictError, SQLiteStore
from kal_subah.school_portal import MAX_UPLOAD_BYTES, PortalAccessError, SchoolPortal, grant_id
from kal_subah.service import Service, utcnow
from kal_subah.settings import Settings


REVIEWER = {"sub": "operator-1", "groups": ["reviewers"]}
STAFF = {"sub": "teacher-1", "groups": []}
OUTSIDER = {"sub": "other-account", "groups": []}
TEXT = ("[Page 1]\nSynthetic School Circular TEST/001. "
        "Class 4 will attend online tomorrow. Online classes begin at 09:30. "
        "Class 9 will attend physically tomorrow. No class may start before 09:00. "
        "Scheduled examinations follow their separate examination instructions.")


class SchoolPortalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.service = Service(SQLiteStore(root / "test.sqlite3"),
                               Settings(aws=False, data_dir=root, local_admin_token="test-only", bedrock_model_id=""))
        self.portal = SchoolPortal(self.service)
        self.today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        for number in (1, 2):
            school_id, source_id = f"school-{number}", f"source-{number}"
            completed_at = utcnow()
            self.service.store.put("SCHOOL", school_id,
                                   {"id": school_id, "name": f"Synthetic School {number}",
                                    "district": "Test district", "state": "Test state",
                                    "source_ids": [source_id], "timezone": "Asia/Kolkata"}, 0)
            self.service.store.put("SOURCE", source_id,
                                   {"id": source_id, "name": f"Synthetic school source {number}",
                                    "kind": "school", "school_id": school_id,
                                    "district": "Test district", "state": "Test state",
                                    "url": f"https://school{number}.example.org/circulars",
                                    "allowed_hosts": [f"school{number}.example.org"],
                                    "link_pattern": ".pdf", "max_age_minutes": 120,
                                    "last_checked_at": completed_at, "last_success_at": completed_at,
                                    "status": "healthy", "pending_review": False,
                                    "coverage_review_required": False,
                                    "coverage_note": "Synthetic test coverage, not a real source check."}, 0)

    def tearDown(self):
        self.service.store.db.close()
        self.tmp.cleanup()

    def grant(self, role="publisher", who=STAFF, school_id="school-1"):
        previous = self.service.store.get("STAFF_GRANT", grant_id(school_id, who["sub"]))
        return self.portal.save_grant(REVIEWER, school_id, who["sub"], role, True,
                                      previous["version"] if previous else 0,
                                      "Synthetic test authorization verified by the operator.")

    def revoke(self, who=STAFF, school_id="school-1"):
        previous = self.service.store.get("STAFF_GRANT", grant_id(school_id, who["sub"]))
        return self.portal.save_grant(REVIEWER, school_id, who["sub"], previous["role"], False,
                                      previous["version"], "Synthetic test staff access has been revoked.")

    def payload(self, text=TEXT, source_id="source-1"):
        return {"source_id": source_id, "filename": "official-notice.txt", "content_type": "text/plain",
                "content_base64": base64.b64encode(text.encode("utf-8")).decode("ascii"),
                "confirm_authorized": True}

    def upload(self, who=STAFF, **kwargs):
        return self.portal.upload(who, self.payload(**kwargs))

    def form(self, reference="TEST/001"):
        return {"title": "Synthetic school arrangements", "reference": reference,
                "issued_date": (self.today - timedelta(days=1)).isoformat(),
                "effective_from": self.today.isoformat(), "effective_to": (self.today + timedelta(days=1)).isoformat(),
                "supporting_quote": "Class 4 will attend online tomorrow.", "supporting_page": 1,
                "rules": [
                    {"field": "attendance", "value": "remote", "grades": [4], "activities": ["regular"],
                     "quote": "Class 4 will attend online tomorrow.", "page": 1},
                    {"field": "start_time", "value": "09:30", "grades": [4], "activities": ["regular"],
                     "quote": "Online classes begin at 09:30.", "page": 1},
                    {"field": "attendance", "value": "physical", "grades": [9], "activities": ["regular"],
                     "quote": "Class 9 will attend physically tomorrow.", "page": 1},
                    {"field": "earliest_start", "value": "09:00", "grades": [9], "activities": ["regular"],
                     "quote": "No class may start before 09:00.", "page": 1}], "relations": []}

    def publish(self, doc, who=STAFF, form=None):
        return self.portal.approve(who, doc["id"], form or self.form(), doc["version"],
                                   "Checked the complete original and every quoted instruction.", True)

    def decision(self, grade=4, **changes):
        request = {"school_id": "school-1", "grade": grade, "date": self.today.isoformat(),
                   "activity": "regular", "mode": "live"}
        request.update(changes)
        return self.service.decide(request)

    def test_signed_in_account_does_not_acquire_school_access(self):
        self.assertEqual(self.portal.bootstrap(STAFF)["schools"], [])
        with self.assertRaises(PortalAccessError):
            self.upload()
        self.assertEqual(self.service.store.list("DOCUMENT"), [])

    def test_grants_are_school_scoped_and_only_reviewer_managed(self):
        with self.assertRaises(PortalAccessError):
            self.portal.save_grant(STAFF, "school-1", STAFF["sub"], "publisher", True, 0,
                                   "I claim that I work for this school.")
        self.grant()
        context = self.portal.bootstrap(STAFF)
        self.assertEqual([s["id"] for s in context["schools"]], ["school-1"])
        self.assertEqual([s["id"] for s in context["sources"]], ["source-1"])
        self.assertFalse(context["can_manage_access"])
        self.assertTrue(context["permissions"][0]["can_publish"])
        with self.assertRaises(PortalAccessError):
            self.upload(source_id="source-2")
        with self.assertRaises(PortalAccessError):
            self.portal.list_grants(STAFF, "school-1")

    def test_reviewer_can_manage_registered_schools_without_staff_grant(self):
        context = self.portal.bootstrap(REVIEWER)
        self.assertEqual({s["id"] for s in context["schools"]}, {"school-1", "school-2"})
        self.assertTrue(context["can_manage_access"])
        self.assertEqual(self.upload(who=REVIEWER)["status"], "pending")

    def test_anonymous_or_malformed_identity_is_denied(self):
        for who in ({}, {"sub": ""}, {"sub": "../account"}, {"sub": STAFF["sub"], "groups": "reviewers"}):
            with self.subTest(who=who), self.assertRaises(PortalAccessError):
                self.portal.upload(who, self.payload())

    def test_grant_validation_rejects_unknown_roles_and_coercion(self):
        for role, active, expected in (("owner", True, 0), ("publisher", 1, 0), ("publisher", True, True)):
            with self.subTest(role=role, active=active, expected=expected), self.assertRaises(ValueError):
                self.portal.save_grant(REVIEWER, "school-1", STAFF["sub"], role, active, expected,
                                       "Synthetic school authorization was checked.")

    def test_stale_grant_edit_does_not_write_a_partial_audit(self):
        original = self.grant()
        self.grant(role="submitter")
        audit_count = len(self.service.store.list("AUDIT"))
        with self.assertRaises(ConflictError):
            self.portal.save_grant(REVIEWER, "school-1", STAFF["sub"], "publisher", True,
                                   original["version"], "Trying to write an outdated grant.")
        self.assertEqual(len(self.service.store.list("AUDIT")), audit_count)
        self.assertEqual(self.portal.bootstrap(STAFF)["permissions"][0]["role"], "submitter")

    def test_revocation_stops_read_and_write_access(self):
        self.grant()
        document = self.upload()
        self.revoke()
        self.assertEqual(self.portal.bootstrap(STAFF)["schools"], [])
        for operation in (lambda: self.portal.get_document(STAFF, document["id"]),
                          lambda: self.upload(), lambda: self.publish(document)):
            with self.subTest(operation=operation), self.assertRaises(PortalAccessError):
                operation()

    def test_submitter_can_upload_and_preview_but_cannot_publish_or_reject(self):
        self.grant(role="submitter")
        document = self.upload()
        self.assertEqual(self.portal.preview(STAFF, document["id"], self.form())["notice"]["review_status"], "pending")
        with self.assertRaises(PortalAccessError):
            self.publish(document)
        with self.assertRaises(PortalAccessError):
            self.portal.reject(STAFF, document["id"], document["version"], "Reject this school notice.")
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_private_upload_keeps_exact_original_and_never_invents_a_web_link(self):
        self.grant()
        document = self.upload()
        self.assertEqual(document["origin_kind"], "staff_upload")
        self.assertRegex(document["url"], r"^urn:kal-subah:upload:[a-f0-9]{64}$")
        self.assertEqual(document["sha256"], hashlib.sha256(TEXT.encode()).hexdigest())
        self.assertEqual((self.service.config.data_dir / document["evidence_key"]).read_bytes(), TEXT.encode())
        self.assertEqual(document["submitted_by"], STAFF["sub"])
        self.assertEqual(document["status"], "pending")
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_upload_and_preview_do_not_publish_or_advance_coverage(self):
        self.grant()
        before = self.service.store.get("SOURCE", "source-1")
        document = self.upload()
        preview = self.portal.preview(STAFF, document["id"], self.form())
        self.assertIsNone(preview["notice"]["reviewed_at"])
        self.assertEqual(preview["expected_version"], document["version"])
        self.assertEqual(preview["notice"]["school_ids"], ["school-1"])
        self.assertEqual(self.service.store.list("NOTICE"), [])
        self.assertEqual(self.decision()["attendance"], "unknown")
        after = self.service.store.get("SOURCE", "source-1")
        self.assertEqual(after["last_success_at"], before["last_success_at"])
        self.assertEqual(after["last_checked_at"], before["last_checked_at"])

    def test_repeated_upload_is_idempotent(self):
        self.grant()
        first, second = self.upload(), self.upload()
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.service.store.list("DOCUMENT")), 1)

    def test_invalid_uploads_are_rejected_before_storage(self):
        self.grant()
        changes = [
            {"filename": "../notice.txt"}, {"filename": "notice\r\n.txt"},
            {"filename": "notice.html", "content_type": "text/html"},
            {"content_base64": "data:text/plain;base64,AAAA"},
            {"content_base64": "!!!!"}, {"confirm_authorized": False}, {"confirm_authorized": 1},
            {"content_base64": base64.b64encode(b"\xff" * 40).decode()},
            {"content_base64": base64.b64encode(b"A" * 40 + b"\x00").decode()},
            {"filename": "notice.pdf", "content_type": "application/pdf"},
            {"school_id": "school-2"},
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.portal.upload(STAFF, {**self.payload(), **change})
        self.assertEqual(self.service.store.list("DOCUMENT"), [])

    def test_oversized_original_and_text_are_rejected(self):
        self.grant()
        for raw in (b"A" * (MAX_UPLOAD_BYTES + 1), b"A" * 140001):
            data = {**self.payload(), "content_base64": base64.b64encode(raw).decode()}
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                self.portal.upload(STAFF, data)
        self.assertEqual(self.service.store.list("DOCUMENT"), [])

    def test_valid_scanned_pdf_waits_for_transcription(self):
        self.grant()
        writer, output = PdfWriter(), io.BytesIO()
        writer.add_blank_page(width=300, height=300)
        writer.write(output)
        raw = output.getvalue()
        document = self.portal.upload(STAFF, {**self.payload(), "filename": "scan.pdf", "content_type": "application/pdf",
                                              "content_base64": base64.b64encode(raw).decode()})
        self.assertEqual(document["status"], "needs_ocr")
        self.assertEqual((self.service.config.data_dir / document["evidence_key"]).read_bytes(), raw)
        with self.assertRaises(ValueError):
            self.portal.preview(STAFF, document["id"], self.form())
        transcribed = self.portal.transcribe(STAFF, document["id"], TEXT, document["version"],
                                             "Synthetic transcription checked against original scan.", True)
        self.assertEqual(transcribed["status"], "pending")
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_encrypted_or_excessively_long_pdf_is_rejected(self):
        self.grant()
        for encrypted in (True, False):
            writer, output = PdfWriter(), io.BytesIO()
            for _ in range(1 if encrypted else 26):
                writer.add_blank_page(width=300, height=300)
            if encrypted:
                writer.encrypt("test-password")
            writer.write(output)
            with self.subTest(encrypted=encrypted), self.assertRaises(ValueError):
                self.portal.upload(STAFF, {**self.payload(), "filename": "notice.pdf", "content_type": "application/pdf",
                                           "content_base64": base64.b64encode(output.getvalue()).decode()})

    def test_guided_review_rejects_forged_quotes_scope_dates_or_grade_values(self):
        self.grant()
        document = self.upload()
        for tamper in ("quote", "page", "school", "source", "future", "dates", "zero_grade", "duplicate_grade", "boolean_grade", "empty", "withdrawal"):
            form = self.form()
            if tamper == "quote":
                form["rules"][0]["quote"] = "All school pupils must stay home permanently."
            elif tamper == "page":
                form["supporting_page"] = 2
            elif tamper == "school":
                form["school_ids"] = ["school-2"]
            elif tamper == "source":
                form["source_id"] = "source-2"
            elif tamper == "future":
                form["issued_date"] = (self.today + timedelta(days=2)).isoformat()
            elif tamper == "dates":
                form["effective_to"] = (self.today - timedelta(days=1)).isoformat()
            elif tamper == "zero_grade":
                form["rules"][0]["grades"] = [0]
            elif tamper == "duplicate_grade":
                form["rules"][0]["grades"] = [4, 4]
            elif tamper == "boolean_grade":
                form["rules"][0]["grades"] = [True]
            elif tamper == "empty":
                form["rules"] = []
            else:
                form["relations"] = [{"kind": "withdraws", "target_notice_id": "missing",
                                       "rule_ids": [], "quote": "Class 4 will attend online tomorrow.", "page": 1}]
            with self.subTest(tamper=tamper), self.assertRaises(ValueError):
                self.portal.preview(STAFF, document["id"], form)
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_publication_requires_explicit_confirmation(self):
        self.grant()
        document = self.upload()
        for confirmed in (False, 1, "true", None):
            with self.subTest(confirmed=confirmed), self.assertRaises(ValueError):
                self.portal.approve(STAFF, document["id"], self.form(), document["version"],
                                    "Checked the original notice carefully.", confirmed)
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_complete_upload_review_to_two_children_path(self):
        self.grant()
        document = self.upload()
        notice = self.publish(document)
        self.assertEqual(notice["review_status"], "approved")
        junior, senior = self.decision(4), self.decision(9)
        self.assertEqual((junior["status"], junior["attendance"], junior["start_time"]), ("confirmed", "remote", "09:30"))
        self.assertEqual((senior["status"], senior["attendance"]), ("confirmed", "physical"))
        self.assertEqual(senior["earliest_start"], "09:00")
        self.assertIsNone(senior["start_time"], "A lower bound must not become an exact reporting time")
        self.assertEqual(self.decision(5)["attendance"], "unknown")
        self.assertEqual(self.decision(4, activity="exam")["attendance"], "unknown")
        self.assertTrue(all(e["url"].startswith("urn:kal-subah:upload:") for e in junior["evidence"]))
        self.assertTrue(any(a["action"] == "notice.approved" for a in self.service.store.list("AUDIT")))

    def test_upload_and_approval_do_not_make_an_unchecked_source_fresh(self):
        self.grant()
        source = self.service.store.get("SOURCE", "source-1")
        source.update(last_success_at=None, last_checked_at=None, status="unconfigured", coverage_review_required=True)
        self.service.store.put("SOURCE", "source-1", source, source["version"])
        self.publish(self.upload())
        result = self.decision()
        self.assertNotEqual(result["status"], "confirmed")
        self.assertEqual(result["attendance"], "unknown")
        self.assertIsNone(self.service.store.get("SOURCE", "source-1")["last_success_at"])

    def test_stale_document_version_cannot_publish(self):
        self.grant()
        document = self.upload()
        self.portal.transcribe(STAFF, document["id"], TEXT + " Additional checked text.", document["version"],
                               "Updated transcription after checking the original.", True)
        with self.assertRaises(ConflictError):
            self.publish(document)
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_revocation_racing_with_publication_rolls_back_publication(self):
        self.grant()
        document = self.upload()
        original_atomic = self.service.store.atomic
        raced = False

        def revoke_first(writes):
            nonlocal raced
            if not raced and any(kind == "NOTICE" for kind, _, _, _ in writes):
                raced = True
                key = grant_id("school-1", STAFF["sub"])
                record = self.service.store.get("STAFF_GRANT", key)
                original_atomic([("STAFF_GRANT", key, {**record, "active": False}, record["version"])])
            return original_atomic(writes)

        with patch.object(self.service.store, "atomic", side_effect=revoke_first), self.assertRaises(ConflictError):
            self.publish(document)
        self.assertTrue(raced)
        self.assertEqual(self.service.store.list("NOTICE"), [])
        self.assertEqual(self.service.store.get("DOCUMENT", document["id"])["status"], "pending")
        self.assertFalse(any(a["action"] == "notice.approved" for a in self.service.store.list("AUDIT")))

    def test_revocation_racing_with_upload_rolls_back_record(self):
        self.grant()
        original_atomic = self.service.store.atomic
        raced = False

        def revoke_first(writes):
            nonlocal raced
            if not raced and any(kind == "DOCUMENT" for kind, _, _, _ in writes):
                raced = True
                key = grant_id("school-1", STAFF["sub"])
                record = self.service.store.get("STAFF_GRANT", key)
                original_atomic([("STAFF_GRANT", key, {**record, "active": False}, record["version"])])
            return original_atomic(writes)

        with patch.object(self.service.store, "atomic", side_effect=revoke_first), self.assertRaises(ConflictError):
            self.upload()
        self.assertEqual(self.service.store.list("DOCUMENT"), [])
        self.assertEqual(self.service.store.list("NOTICE"), [])

    def test_cross_school_document_access_and_mutations_are_denied(self):
        self.grant()
        other = self.upload(who=REVIEWER, source_id="source-2")
        self.assertEqual(self.portal.list_documents(STAFF), [])
        operations = [lambda: self.portal.get_document(STAFF, other["id"]),
                      lambda: self.portal.preview(STAFF, other["id"], self.form()),
                      lambda: self.publish(other),
                      lambda: self.portal.reject(STAFF, other["id"], other["version"], "Reject unrelated notice."),
                      lambda: self.portal.transcribe(STAFF, other["id"], TEXT, other["version"], "Change unrelated notice.", True)]
        for operation in operations:
            with self.subTest(operation=operation), self.assertRaises(PortalAccessError):
                operation()

    def test_staff_cannot_use_an_authority_source_or_document(self):
        self.grant()
        source = {**self.service.store.get("SOURCE", "source-1"), "id": "authority-1", "kind": "authority", "school_id": None}
        self.service.store.put("SOURCE", "authority-1", source, 0)
        raw = TEXT.encode()
        document = self.service.ingest_download("authority-1", Download("https://school1.example.org/notice.txt", raw,
                                                                         "text/plain", hashlib.sha256(raw).hexdigest()), REVIEWER["sub"])
        with self.assertRaises(PortalAccessError):
            self.portal.get_document(STAFF, document["id"])
        with self.assertRaises(PortalAccessError):
            self.upload(source_id="authority-1")
        self.assertFalse(any(s["id"] == "authority-1" for s in self.portal.bootstrap(REVIEWER)["sources"]))

    def test_internal_authority_guidance_requires_explicit_supported_scope(self):
        source = {**self.service.store.get("SOURCE", "source-1"), "id": "authority-1", "kind": "authority", "school_id": None}
        self.service.store.put("SOURCE", "authority-1", source, 0)
        school = self.service.store.get("SCHOOL", "school-1")
        school["source_ids"].append("authority-1")
        self.service.store.put("SCHOOL", "school-1", school, school["version"])
        raw = TEXT.encode()
        document = self.service.ingest_download("authority-1", Download("https://school1.example.org/notice.txt", raw,
                                                                         "text/plain", hashlib.sha256(raw).hexdigest()), REVIEWER["sub"])
        with self.assertRaises(ValueError):
            self.portal.build_candidate(document, self.form())
        form = {**self.form(), "school_ids": ["school-1"]}
        candidate = self.portal.build_candidate(document, form)
        self.assertEqual(candidate["school_ids"], ["school-1"])
        self.assertEqual(candidate["review_status"], "pending")

    def test_reopen_preserves_audit_and_removes_old_interpretation(self):
        self.grant()
        document = self.upload()
        old = self.publish(document)
        current = self.portal.get_document(STAFF, document["id"])
        reopened = self.portal.reopen(STAFF, document["id"], current["version"],
                                      "The interpretation used a wrong class; recheck original.")
        self.assertEqual(self.decision()["attendance"], "unknown")
        corrected = self.form()
        corrected["rules"] = corrected["rules"][2:]
        self.publish(reopened, form=corrected)
        self.assertEqual(self.decision(4)["attendance"], "unknown")
        self.assertEqual(self.decision(9)["attendance"], "physical")
        self.assertIsNotNone(self.service.store.get("INTERPRETATION_RETRACTION", old["id"]))
        self.assertEqual(len(self.service.store.list("NOTICE")), 2)

    def _partial_withdrawal_after_scope_correction(self, change):
        """A correction cannot silently change a partial withdrawal's meaning."""
        self.grant()

        def form_for(reference, quote, rules, *, relations=None, routine=False, issued_days=5):
            return {"title": reference, "reference": reference,
                    "issued_date": (self.today - timedelta(days=issued_days)).isoformat(),
                    "effective_from": (self.today - timedelta(days=7)).isoformat(),
                    "effective_to": (self.today + timedelta(days=30)).isoformat(),
                    "notice_type": "routine" if routine else "instruction",
                    "supporting_quote": quote, "supporting_page": 1,
                    "rules": rules, "relations": relations or []}

        def attendance(value, quote, weekdays):
            return {"field": "attendance", "value": value, "grades": [4], "activities": ["regular"],
                    "weekdays": weekdays, "quote": quote, "page": 1}

        baseline_quote = "Class 4 attends physically on normal weekdays."
        baseline_doc = self.upload(text="[Page 1]\n" + baseline_quote)
        self.publish(baseline_doc, form=form_for("TERM/001", baseline_quote,
                     [attendance("physical", baseline_quote, [0, 1, 2, 3, 4])], routine=True))
        quote = "Class 4 attends online on Tuesdays."
        document = self.upload(text="[Page 1]\n" + quote + " The term's Tuesday arrangement is stated here.")
        original_form = form_for("EXCEPTION/001", quote,
                                 [attendance("remote", quote, [0] if change == "weekday" else [1])], issued_days=4)
        original = self.publish(document, form=original_form)
        withdrawal_quote = ("Withdraw the Monday arrangement in EXCEPTION/001." if change == "weekday"
                            else "Withdraw the dated attendance instruction in EXCEPTION/001.")
        control_doc = self.upload(text="[Page 1]\n" + withdrawal_quote + " Other arrangements remain unchanged.")
        control = self.publish(control_doc, form=form_for("WITHDRAWAL/001", withdrawal_quote, [], issued_days=3,
                  relations=[{"kind": "withdraws", "target_notice_id": original["id"], "rule_ids": ["rule-1"],
                              "quote": withdrawal_quote, "page": 1}]))
        current = self.portal.get_document(STAFF, document["id"])
        reopened = self.portal.reopen(STAFF, document["id"], current["version"],
                                     "The original's weekday or routine classification was read incorrectly.")
        corrected_form = copy.deepcopy(original_form)
        if change == "weekday":
            corrected_form["rules"][0]["weekdays"] = [1]
        else:
            corrected_form["notice_type"] = "routine"
        self.publish(reopened, form=corrected_form)
        derived = next(n for n in self.service.current_notices() if n["id"] == control["id"])
        self.assertEqual(derived["review_status"], "pending")
        self.assertEqual(derived["relations"][0]["target_notice_id"], original["id"])
        tuesday = self.today + timedelta(days=(1 - self.today.weekday()) % 7)
        answer = self.decision(grade=4, date=tuesday.isoformat())
        self.assertNotEqual(answer["status"], "confirmed")
        self.assertEqual(answer["attendance"], "unknown")

    def test_weekday_correction_requires_partial_withdrawal_dependency_review(self):
        self._partial_withdrawal_after_scope_correction("weekday")

    def test_notice_type_correction_requires_partial_withdrawal_dependency_review(self):
        self._partial_withdrawal_after_scope_correction("notice_type")

    def test_source_issuer_cannot_be_reassigned_after_original_collection(self):
        self.grant()
        self.upload()
        source = self.service.store.get("SOURCE", "source-1")
        reassigned = {**source, "kind": "authority", "school_id": None, "name": "Synthetic authority"}
        with self.assertRaises(ValueError):
            self.service.save_source("source-1", reassigned, source["version"], REVIEWER["sub"])
        self.assertEqual(self.service.store.get("SOURCE", "source-1")["kind"], "school")

    def test_source_configuration_change_during_approval_prevents_commit(self):
        self.grant()
        document = self.upload()
        original_atomic = self.service.store.atomic
        raced = False

        def configure_first(writes):
            nonlocal raced
            if not raced and any(kind == "NOTICE" for kind, _, _, _ in writes):
                raced = True
                source = self.service.store.get("SOURCE", "source-1")
                self.service.save_source("source-1", {**source, "url": "https://school1.example.org/new-listing"},
                                         source["version"], REVIEWER["sub"])
            return original_atomic(writes)

        with patch.object(self.service.store, "atomic", side_effect=configure_first), self.assertRaises(ConflictError):
            self.publish(document)
        self.assertTrue(raced)
        self.assertEqual(self.service.store.list("NOTICE"), [])
        self.assertEqual(self.service.store.get("DOCUMENT", document["id"])["status"], "pending")

    def test_upload_rechecks_source_scope_after_reading_original(self):
        from kal_subah import school_portal
        self.grant()
        real_extract = school_portal.extract_text
        raced = False

        def reassign_source(result, config):
            nonlocal raced
            checked = real_extract(result, config)
            if not raced:
                raced = True
                source = self.service.store.get("SOURCE", "source-1")
                self.service.save_source("source-1", {**source, "school_id": "school-2"},
                                         source["version"], REVIEWER["sub"])
            return checked

        with patch.object(school_portal, "extract_text", side_effect=reassign_source), self.assertRaises(ConflictError):
            self.upload()
        self.assertTrue(raced)
        self.assertEqual(self.service.store.list("DOCUMENT"), [])


if __name__ == "__main__":
    unittest.main()
