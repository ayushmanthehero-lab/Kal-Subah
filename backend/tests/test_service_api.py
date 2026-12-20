"""Integration checks for collection, review, storage, and authentication boundaries."""
from __future__ import annotations

import copy
import hashlib
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from kal_subah.acquisition import Download, FetchError
from kal_subah.repository import ConflictError, SQLiteStore
from kal_subah.service import Service, utcnow
from kal_subah.settings import Settings


TEXT = "[Page 1]\nClasses 4 and 9 will attend online tomorrow. Online classes begin at 09:30. Examinations need separate confirmation."


@pytest.fixture
def service(tmp_path):
    cfg = Settings(aws=False, data_dir=tmp_path, local_admin_token="test-local-token", bedrock_model_id="")
    s = Service(SQLiteStore(tmp_path / "test.sqlite3"), cfg)
    now = utcnow()
    s.store.put("SCHOOL", "school-1", {"id": "school-1", "name": "Test School", "district": "Test", "state": "Test", "source_ids": ["authority-1"], "timezone": "Asia/Kolkata"}, 0)
    s.store.put("SOURCE", "authority-1", {"id": "authority-1", "name": "Test authority", "kind": "authority", "school_id": None, "district": "Test", "state": "Test", "url": "https://school.example.org/notices", "allowed_hosts": ["school.example.org"], "link_pattern": ".pdf", "max_age_minutes": 120, "last_checked_at": now, "last_success_at": now, "status": "healthy", "pending_review": False, "coverage_review_required": False, "known_links": ["https://school.example.org/notice.pdf"]}, 0)
    yield s
    s.store.db.close()


def collected(service, monkeypatch, text=TEXT, url="https://school.example.org/notice.pdf"):
    raw = text.encode()
    result = Download(url, raw, "text/plain", hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr("kal_subah.service.download", lambda *args: result)
    return service.ingest("authority-1", url, "reviewer-1")


def proposal(doc, notice_id="notice-1"):
    evidence = {"source_id": doc["source_id"], "document_id": doc["id"], "url": doc["url"], "quote": "Classes 4 and 9 will attend online tomorrow.", "page": 1}
    return {"id": notice_id, "title": "Test online instruction", "source_id": doc["source_id"], "document_id": doc["id"], "reference": "TEST/001", "issued_at": "2020-01-01T12:00:00+05:30", "observed_at": doc["observed_at"], "effective_from": "2020-01-01", "effective_to": "2099-12-31", "school_ids": ["school-1"], "district": "Test", "state": "Test", "review_status": "pending", "rules": [{"id": "online-4", "field": "attendance", "value": "remote", "grades": [4], "activities": ["regular"], "evidence": [evidence]}], "relations": [], "evidence": [evidence]}


def decide(s, **changes):
    req = {"school_id": "school-1", "grade": 4, "date": (date.today() + timedelta(days=1)).isoformat(), "activity": "regular", "mode": "live"}
    req.update(changes)
    return s.decide(req)


def approve(s, doc, item=None):
    return s.approve(doc["id"], item or proposal(doc), doc["version"], "Checked the full original document and scope.", "reviewer-1")


def test_collection_cannot_publish_instruction(service, monkeypatch):
    doc = collected(service, monkeypatch)
    assert doc["status"] == "pending"
    assert not service.store.list("NOTICE")
    assert decide(service)["attendance"] == "unknown"
    assert service.store.get("SOURCE", "authority-1")["pending_review"]
    assert (service.config.data_dir / doc["evidence_key"]).read_bytes() == TEXT.encode()


def test_review_publishes_only_target_grade_with_atomic_audit(service, monkeypatch):
    doc = collected(service, monkeypatch)
    notice = approve(service, doc)
    assert notice["reviewed_at"]
    assert datetime.fromisoformat(notice["observed_at"]) == datetime.fromisoformat(doc["observed_at"])
    assert decide(service)["attendance"] == "remote"
    assert decide(service, grade=9)["attendance"] == "unknown"
    assert service.store.get("DOCUMENT", doc["id"])["status"] == "approved"
    assert any(a["action"] == "notice.approved" for a in service.store.list("AUDIT"))


def test_old_review_version_cannot_partially_publish(service, monkeypatch):
    doc = collected(service, monkeypatch)
    service.transcribe(doc["id"], TEXT + " Corrected transcription.", doc["version"], "Compared original text carefully.", "reviewer-2")
    with pytest.raises(ConflictError):
        approve(service, doc)
    assert not service.store.list("NOTICE")
    assert service.store.get("DOCUMENT", doc["id"])["status"] == "pending"
    assert not any(a["action"] == "notice.approved" for a in service.store.list("AUDIT"))


@pytest.mark.parametrize("tamper", ["quote", "source", "url", "page", "geography", "empty", "future"])
def test_invalid_interpretations_are_rejected(service, monkeypatch, tamper):
    doc = collected(service, monkeypatch)
    n = proposal(doc)
    if tamper == "quote":
        n["rules"][0]["evidence"][0]["quote"] = "School is definitely closed next year."
    elif tamper == "source":
        n["source_id"] = "other-authority"
    elif tamper == "url":
        n["evidence"][0]["url"] = "https://evil.example/forged"
    elif tamper == "page":
        n["evidence"][0]["page"] = 2
    elif tamper == "geography":
        n["district"] = "Different district"
    elif tamper == "empty":
        n["rules"] = []
    else:
        n["issued_at"] = "2099-01-01T00:00:00Z"
    with pytest.raises(ValueError):
        approve(service, doc, n)
    assert not service.store.list("NOTICE")


def test_quote_must_appear_on_claimed_page(service, monkeypatch):
    doc = collected(service, monkeypatch, TEXT + "\n[Page 2]\nThis page contains an unrelated schedule.")
    doc["page_count"] = 2
    doc = service.store.put("DOCUMENT", doc["id"], doc, doc["version"])
    item = proposal(doc)
    item["evidence"][0]["page"] = 2
    with pytest.raises(ValueError, match="cited page"):
        approve(service, doc, item)


def test_changed_bytes_invalidate_old_approved_answer(service, monkeypatch):
    doc = collected(service, monkeypatch)
    approve(service, doc)
    assert decide(service)["status"] == "confirmed"
    newer = collected(service, monkeypatch, TEXT + " An amendment changes tomorrow's arrangements.")
    assert newer["id"] != doc["id"]
    assert service.store.get("DOCUMENT", doc["id"])["replaced_by"] == newer["id"]
    assert service.current_notices()[0]["integrity_status"] == "changed"
    assert decide(service)["attendance"] == "unknown"
    assert (service.config.data_dir / doc["evidence_key"]).exists()

def test_reviewed_replacement_recovers_after_original_bytes_change(service, monkeypatch):
    first = collected(service, monkeypatch)
    approve(service, first)
    text = TEXT + " This notice supersedes TEST/001."
    second = collected(service, monkeypatch, text)
    replacement = proposal(second, "notice-replacement")
    replacement["reference"] = "TEST/002"
    replacement["relations"] = [{"kind": "supersedes", "target_notice_id": "notice-1", "rule_ids": [],
                                  "evidence": [{"source_id": second["source_id"], "document_id": second["id"], "url": second["url"], "quote": "This notice supersedes TEST/001.", "page": 1}]}]
    approve(service, second, replacement)
    assert decide(service)["status"] == "confirmed"
    assert decide(service)["attendance"] == "remote"


def test_reviewer_can_correct_interpretation_without_rewriting_history(service, monkeypatch):
    doc = collected(service, monkeypatch)
    original = approve(service, doc)
    assert decide(service)["attendance"] == "remote"
    latest = service.store.get("DOCUMENT", doc["id"])
    reopened = service.reopen(doc["id"], latest["version"], "The original interpretation used the wrong class scope.", "reviewer-2")
    assert reopened["status"] == "pending"
    assert reopened["candidate"]["id"] != original["id"]
    assert service.store.get("NOTICE", original["id"])["review_status"] == "approved"
    assert service.current_notices()[0]["review_status"] == "rejected"
    assert decide(service)["attendance"] == "unknown"
    corrected = reopened["candidate"]
    corrected["rules"][0]["grades"] = [9]
    approve(service, reopened, corrected)
    assert decide(service, grade=9)["attendance"] == "remote"
    assert decide(service, grade=4)["attendance"] == "unknown"
    assert len(service.store.list("NOTICE")) == 2
    assert len(service.store.list("INTERPRETATION_RETRACTION")) == 1
    assert service.store.get("NOTICE", original["id"])["rules"][0]["grades"] == [4]


def test_duplicate_download_is_idempotent(service, monkeypatch):
    first = collected(service, monkeypatch)
    second = collected(service, monkeypatch)
    assert first["id"] == second["id"]
    assert len(service.store.list("DOCUMENT")) == 1

def test_return_to_earlier_bytes_requires_new_review(service, monkeypatch):
    first = collected(service, monkeypatch)
    approve(service, first)
    second = collected(service, monkeypatch, TEXT + " Different published bytes.")
    second_proposal = proposal(second, "notice-2")
    second_proposal["reference"] = "TEST/002"
    approve(service, second, second_proposal)
    returned = collected(service, monkeypatch)
    assert returned["id"] not in (first["id"], second["id"])
    assert returned["sha256"] == first["sha256"]
    assert returned["status"] == "pending"
    assert service.store.get("DOCUMENT", second["id"])["replaced_by"] == returned["id"]
    assert service.store.get("SOURCE", "authority-1")["pending_review"] is True
    assert decide(service)["attendance"] == "unknown"
    # A repeated observation of that latest A is still idempotent.
    assert collected(service, monkeypatch)["id"] == returned["id"]
    with pytest.raises(ValueError, match="already belong"):
        approve(service, returned, proposal(returned, "notice-reappearing"))


@pytest.mark.parametrize("correction,partial", [("grade", False), ("reference", False), ("grade", True), ("unchanged", True)])
def test_withdrawal_dependencies_survive_interpretation_corrections(service, monkeypatch, correction, partial):
    first = collected(service, monkeypatch)
    approve(service, first)
    withdrawal_doc = collected(service, monkeypatch, "[Page 1]\nThis notice withdraws TEST/001 with immediate effect. No replacement timetable is established.", "https://school.example.org/withdrawal.pdf")
    withdrawal = proposal(withdrawal_doc, "withdrawal-1")
    withdrawal.update(reference="TEST/002", issued_at="2020-01-02T12:00:00+05:30", rules=[])
    ev = {"source_id": withdrawal_doc["source_id"], "document_id": withdrawal_doc["id"], "url": withdrawal_doc["url"], "quote": "This notice withdraws TEST/001 with immediate effect.", "page": 1}
    withdrawal["evidence"] = [ev]
    withdrawal["relations"] = [{"kind": "withdraws", "target_notice_id": "notice-1", "rule_ids": ["online-4"] if partial else [], "evidence": [ev]}]
    approve(service, withdrawal_doc, withdrawal)
    current = service.store.get("DOCUMENT", first["id"])
    reopened = service.reopen(first["id"], current["version"], "Recheck the earlier interpretation against the original.", "reviewer")
    corrected = reopened["candidate"]
    grade = 4
    if correction == "grade":
        corrected["rules"][0]["grades"] = [9]
        grade = 9
    elif correction == "reference":
        corrected["reference"] = "TEST/OTHER"
    approve(service, reopened, corrected)
    outcome = decide(service, grade=grade)
    assert outcome["attendance"] == "unknown"
    assert outcome["status"] != "confirmed"
    derived_withdrawal = next(n for n in service.current_notices() if n["id"] == "withdrawal-1")
    if correction == "reference" or (partial and correction == "grade"):
        assert derived_withdrawal["review_status"] == "pending"
    else:
        assert derived_withdrawal["relations"][0]["target_notice_id"] == corrected["id"]
    assert service.store.get("NOTICE", "withdrawal-1")["relations"][0]["target_notice_id"] == "notice-1"


def test_source_configuration_change_cannot_receive_old_check_success(service, monkeypatch):
    listing = Download("https://school.example.org/notices", b'<a href="notice.pdf">A notice</a>', "text/html", "old-listing")
    monkeypatch.setattr("kal_subah.service.download", lambda *_: listing)
    def change_config(*_):
        current = service.store.get("SOURCE", "authority-1")
        changed = dict(current, url="https://school.example.org/new-listing")
        service.save_source("authority-1", changed, current["version"], "reviewer-2")
        return {"id": "dummy"}
    monkeypatch.setattr(service, "ingest", change_config)
    with pytest.raises(ConflictError, match="configuration changed"):
        service.check_source("authority-1")
    updated = service.store.get("SOURCE", "authority-1")
    assert updated["last_success_at"] is None
    assert updated["status"] == "error"


def test_source_configuration_cannot_forge_freshness(service):
    old = service.store.get("SOURCE", "authority-1")
    changed = copy.deepcopy(old)
    changed.update(monitor_enabled=True, status="healthy", pending_review=False, coverage_review_required=False, coverage_reviewed_at=utcnow(), known_links=["fake"])
    saved = service.save_source("authority-1", changed, old["version"], "reviewer")
    assert saved["monitor_enabled"] is True
    assert saved["last_success_at"] is None
    assert saved["status"] == "unconfigured"
    assert saved["coverage_review_required"] is True
    assert saved["known_links"] == []
    with pytest.raises(ValueError):
        service.acknowledge_coverage("authority-1", saved["version"], "I have checked all sources.", "reviewer")


def test_source_failure_preserves_last_success_but_stops_fresh_claim(service, monkeypatch):
    before = service.store.get("SOURCE", "authority-1")["last_success_at"]
    def fail(*_):
        raise FetchError("Source is unreachable")
    monkeypatch.setattr("kal_subah.service.download", fail)
    with pytest.raises(FetchError):
        service.check_source("authority-1")
    source = service.store.get("SOURCE", "authority-1")
    assert source["last_success_at"] == before
    assert source["status"] == "error"
    assert decide(service)["attendance"] == "unknown"


def test_single_pdf_never_establishes_source_coverage(service, monkeypatch):
    monkeypatch.setattr("kal_subah.service.download", lambda *_: Download("https://school.example.org/one.pdf", b"%PDF-", "application/pdf", "fake"))
    with pytest.raises(FetchError, match="single PDF"):
        service.check_source("authority-1")
    assert service.store.get("SOURCE", "authority-1")["status"] == "error"


def test_new_school_is_unknown_until_sources_are_explicitly_linked(service):
    school = {"id": "school-2", "name": "Second school", "district": "Test", "state": "Test", "source_ids": [], "timezone": "Asia/Kolkata"}
    created = service.save_school("school-2", school, 0, "reviewer")
    assert decide(service, school_id="school-2")["status"] == "unknown"
    created["source_ids"] = ["authority-1"]
    service.save_school("school-2", created, created["version"], "reviewer")
    assert service.store.get("SCHOOL", "school-2")["source_ids"] == ["authority-1"]
    created["district"] = "Wrong district"
    with pytest.raises(ValueError, match="immutable"):
        service.save_school("school-2", created, 2, "reviewer")


@pytest.fixture
def client(service, monkeypatch):
    from kal_subah import api, security
    monkeypatch.setattr(api, "get_service", lambda: service)
    monkeypatch.setattr(api, "settings", service.config)
    monkeypatch.setattr(security, "settings", service.config)
    with TestClient(api.app, base_url="http://localhost") as c:
        yield c


def test_public_read_and_private_review_are_separate(client):
    assert client.get("/api/schools").status_code == 200
    assert client.get("/api/admin/documents").status_code == 401
    assert client.get("/api/admin/documents", headers={"X-Local-Admin": "wrong"}).status_code == 401
    result = client.get("/api/admin/documents", headers={"X-Local-Admin": "test-local-token"})
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"


def test_host_validation_stops_local_dns_rebinding(client):
    assert client.get("/api/config", headers={"Host": "evil.example"}).status_code == 400


def test_live_request_cannot_supply_replay_clock(client):
    r = client.post("/api/decisions", json={"school_id": "school-1", "grade": 4, "date": "2026-12-15", "mode": "live", "known_as_of": "2024-01-01T00:00:00Z"})
    assert r.status_code == 400
    assert "historical" in r.json()["detail"]


def test_transcription_requires_original_confirmation(client, service, monkeypatch):
    doc = collected(service, monkeypatch)
    r = client.post(f"/api/admin/documents/{doc['id']}/transcribe", headers={"X-Local-Admin": "test-local-token"}, json={"text": TEXT, "expected_version": doc["version"], "review_note": "Checked document text carefully.", "confirm_original_viewed": False})
    assert r.status_code == 422


def test_collected_original_download_requires_reviewer(client, service, monkeypatch):
    doc = collected(service, monkeypatch)
    path = f"/api/admin/documents/{doc['id']}/original"
    assert client.get(path).status_code == 401
    response = client.get(path, headers={"X-Local-Admin": "test-local-token"})
    assert response.content == TEXT.encode()
    assert response.headers["content-disposition"].startswith("attachment")


def test_unknown_school_grade_zero_and_overlarge_requests_fail(client):
    assert client.post("/api/decisions", json={"school_id": "absent", "grade": 4, "date": "2026-12-15"}).status_code == 400
    assert client.post("/api/decisions", json={"school_id": "school-1", "grade": 0, "date": "2026-12-15"}).status_code == 422
    assert client.post("/api/decisions", content="x" * 300_001).status_code == 413


def test_subscription_is_owner_scoped_and_email_off_locally(client):
    headers = {"X-Local-Admin": "test-local-token"}
    body = {"school_id": "school-1", "grade": 4, "activity": "regular", "email_enabled": False}
    r = client.post("/api/me/subscriptions", json=body, headers=headers)
    assert r.status_code == 200
    sid = r.json()["subscription"]["id"]
    assert "owner" not in r.json()["subscription"]
    body["email_enabled"] = True
    assert client.post("/api/me/subscriptions", json=body, headers=headers).status_code == 400
    assert client.delete(f"/api/me/subscriptions/{sid}", headers=headers).status_code == 200


def test_replay_scenarios_use_their_frozen_clock(service):
    service.seed()
    expected = service.decide({"mode": "replay", "scenario_id": "delhi-primary-online"})
    tampered = service.decide({"mode": "replay", "scenario_id": "delhi-primary-online", "known_as_of": "2099-01-01T00:00:00Z"})
    assert expected == tampered
    assert service.store.list("NOTICE") == []


def test_job_failure_is_visible_and_retry_can_complete(service, monkeypatch):
    queued = service.enqueue("check", {"source_id": "authority-1"}, run_local=False)
    def fail(_):
        raise ValueError("A deliberate source error")
    monkeypatch.setattr(service, "check_source", fail)
    with pytest.raises(ValueError):
        service.run_job(queued["job"])
    assert service.store.get("JOB", queued["job_id"])["status"] == "failed"
    monkeypatch.setattr(service, "check_source", lambda _: {"id": "authority-1"})
    service.run_job(queued["job"])
    assert service.store.get("JOB", queued["job_id"])["status"] == "completed"
    assert service.run_job(queued["job"])["status"] == "already_completed"


def test_broken_pdf_does_not_hide_later_circular(service, monkeypatch):
    base = "https://school.example.org/"
    failures = {"missing.pdf"}
    def fetch(url, *_):
        if url == base + "notices":
            body = b'<a href="missing.pdf">Circular 54</a><a href="good.pdf">Circular 54</a>'
            return Download(url, body, "text/html", hashlib.sha256(body).hexdigest())
        if url.split("/")[-1] in failures:
            raise FetchError("Source returned HTTP 404")
        body = b"School circular text. Please read the notice carefully."
        return Download(url, body, "text/plain", hashlib.sha256(body).hexdigest())
    monkeypatch.setattr("kal_subah.service.download", fetch)
    before = service.store.get("SOURCE", "authority-1")
    with pytest.raises(FetchError, match="1 of 2"):
        service.check_source("authority-1")
    current = service.store.get("SOURCE", "authority-1")
    assert current["collection_gaps"][0]["url"] == base+"missing.pdf"
    assert current["status"] == "error"
    assert current["last_success_at"] == before["last_success_at"]
    assert current["known_links"] == before["known_links"]
    assert [d["url"] for d in service.store.list("DOCUMENT")] == [base+"good.pdf"]
    with pytest.raises(ValueError):
        service.acknowledge_coverage("authority-1", current["version"], "coverage checked", "reviewer")
    failures.clear()
    done = service.check_source("authority-1")
    assert not done.get("collection_gaps") and not done["last_error"]
    assert done["coverage_review_required"] and len(service.store.list("DOCUMENT")) == 2


def test_public_download_page_batches_preserve_staff_policy(service):
    import io
    from pypdf import PdfWriter
    from kal_subah.fixtures import DOE
    service.seed()
    def make_pdf(count, host="www.edudel.nic.in"):
        buf = io.BytesIO()
        writer = PdfWriter()
        for _ in range(count):
            writer.add_blank_page(width=100, height=100)
        writer.write(buf)
        data = buf.getvalue()
        return Download(f"https://{host}/notice.pdf", data, "application/pdf", hashlib.sha256(data).hexdigest())
    from kal_subah.acquisition import extract_text
    with pytest.raises(FetchError, match="1 to 25"):
        extract_text(make_pdf(26, "school.example.org"), service.config)
    assert service.ingest_download(DOE, make_pdf(26))["page_count"] == 26
    for pages in (109, 500):
        assert service.ingest_download(DOE, make_pdf(pages))["page_count"] == pages



def test_109_page_text_is_reconstructed_through_final_exception(service,monkeypatch):
    from io import BytesIO
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    from kal_subah.long_documents import draft_input, full_text, text_part
    from kal_subah.fixtures import DOE
    import json
    service.seed()
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"):NameObject("/Font"), NameObject("/Subtype"):NameObject("/Type1"),
                             NameObject("/BaseFont"):NameObject("/Helvetica")})
    ref = writer._add_object(font)
    tail = "Exception: Class 9 exams continue in person."
    for n in range(1,110):
        page = writer.add_blank_page(width=600,height=800)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):ref})})
        stream = DecodedStreamObject()
        line = ("School public instructions page %d. " % n)*55
        if n==109:
            line += tail
        stream.set_data(f"BT /F1 10 Tf 30 600 Td ({line}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    buf=BytesIO()
    writer.write(buf)
    body=buf.getvalue()
    file=Download("https://www.edudel.nic.in/notice.pdf",body,"application/pdf",hashlib.sha256(body).hexdigest())
    doc=service.ingest_download(DOE,file)
    assert doc["page_count"]==109 and doc["text_parts"]>6
    text=full_text(service.store, doc)
    assert len(text)>140000 and tail in text_part(service.store,doc,doc["text_parts"]-1)
    calls=[]
    def fake_model(prompt, section, *args, **kwargs):
        calls.append(section)
        return json.dumps([tail] if tail in section else []), {}
    monkeypatch.setattr("kal_subah.bedrock_ai.converse_bedrock",fake_model)
    assert "[Page 109] "+tail in draft_input(service,doc,"test")
    assert len(calls)==doc["text_parts"]
    assert tail in draft_input(service,doc,"test")
    assert len(calls)==doc["text_parts"]
    monkeypatch.setattr("kal_subah.bedrock_ai.converse_bedrock",lambda *_a,**_k: ('["invented"]',{}))
    with pytest.raises(ValueError,match="Unverified excerpt"):
        draft_input(service,doc,"other")


def test_resume_after_crash_and_retry_older_than_40_links(service,monkeypatch):
    from kal_subah.collection import recover_local
    listing = "".join(f'<a href="{i}.pdf">Notice</a>' for i in range(65)).encode()
    source=service.store.get("SOURCE","authority-1")
    source["max_discovered_documents"]=40
    service.store.put("SOURCE","authority-1",source,source["version"])
    def fetch(url,*args):
        return Download(url,listing,"text/html","listing")
    monkeypatch.setattr("kal_subah.service.download",fetch)
    monkeypatch.setattr("kal_subah.collection.time.sleep",lambda _:None)
    seen=[]
    def ingest(sid,url):
        n=int(url.rsplit("/",1)[1].split(".")[0])
        seen.append(n)
        if n==12 and seen.count(n)==1:
            raise KeyboardInterrupt()
        if n==52 and seen.count(n)==1:
            raise FetchError("Source returned HTTP 503")
    monkeypatch.setattr(service,"ingest",ingest)
    job=service.enqueue("check",{"source_id":"authority-1"},run_local=False)["job"]
    with pytest.raises(KeyboardInterrupt):
        service.run_job(job)
    assert service.store.get("SCAN",job["id"])["cursor"]==12
    recover_local(service)
    assert service.store.get("JOB",job["id"])["status"]=="completed"
    assert seen.count(0)==1 and seen.count(12)==seen.count(52)==2 and seen[-1]==64


def test_aws_check_continues_same_job(service,monkeypatch):
    listing=b'<a href="1.pdf">One</a><a href="2.pdf">Two</a>'
    source=service.store.get("SOURCE","authority-1")
    source["max_discovered_documents"]=1
    service.store.put("SOURCE","authority-1",source,source["version"])
    monkeypatch.setattr("kal_subah.service.download",lambda url,*a:Download(url,listing,"text/html","a"))
    visited=[]
    monkeypatch.setattr(service,"ingest",lambda sid,url:visited.append(url))
    sent=[]
    monkeypatch.setattr("kal_subah.collection.dispatch_next",lambda cfg,job:sent.append(job))
    job=service.enqueue("check",{"source_id":"authority-1"},run_local=False)["job"]
    service.config.aws=True
    service.run_job(job)
    assert len(sent)==len(visited)==1 and sent[0]["id"]==job["id"]
    service.run_job(sent[0])
    assert len(set(visited))==2
    assert service.store.get("JOB",job["id"])["status"]=="completed"



def test_readonly_migration_does_not_overwrite(tmp_path):
    import runpy, sqlite3
    from pathlib import Path
    migrate = runpy.run_path(str(Path(__file__).resolve().parents[2]/"scripts"/"run_local.py"))["import_previous"]
    prev = tmp_path/"old"
    new = tmp_path/"new-install"
    (prev/"evidence").mkdir(parents=True)
    (prev/"evidence"/"proof.txt").write_text("school")
    db=sqlite3.connect(prev/"kal_subah.sqlite3")
    db.execute("create table example (id integer)")
    db.execute("insert into example values (1)")
    db.commit()
    migrate(prev,new)
    db.execute("insert into example values (2)")
    db.commit()
    db.close()
    migrate(prev,new)
    dest=sqlite3.connect(new/"kal_subah.sqlite3")
    assert dest.execute("select * from example").fetchall()==[(1,)]
    dest.close()
    assert (new/"evidence"/"proof.txt").read_text()=="school"
