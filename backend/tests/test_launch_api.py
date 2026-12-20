"""Launch-path HTTP integration tests using real route and role enforcement.

The app and service run normally against temporary SQLite. School sites and the
trusted Cognito JWKS network response are the only mocked external boundaries.
Cognito access tokens use real ephemeral RSA signatures. All school data below
is synthetic; these tests never publish external messages or current advice.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from kal_subah.acquisition import Download, FetchError
from kal_subah.repository import SQLiteStore
from kal_subah.school_portal import MAX_UPLOAD_BYTES, PortalAccessError
from kal_subah.service import Service, utcnow
from kal_subah.settings import Settings


TEXT = ("[Page 1]\nSynthetic school circular API/001. "
        "Class 4 will attend online tomorrow. Online classes begin at 09:30. "
        "Examinations are governed by the separate examination circular.")
NOTE = "Checked the original source, dates, class scope and quoted passages."


def download_result(url, content, content_type="text/plain"):
    raw = content.encode() if isinstance(content, str) else content
    return Download(url, raw, content_type, hashlib.sha256(raw).hexdigest())


def source_record(source_id, *, school_id=None, fresh=False):
    now = utcnow()
    return {"id": source_id, "name": "Synthetic source " + source_id,
            "kind": "school" if school_id else "authority", "school_id": school_id,
            "district": "Test district", "state": "Test state",
            "url": "https://school.example.org/" + source_id + "/circulars",
            "allowed_hosts": ["school.example.org"], "link_pattern": ".txt",
            "max_age_minutes": 120, "last_checked_at": now if fresh else None,
            "last_success_at": now if fresh else None, "status": "healthy" if fresh else "unconfigured",
            "pending_review": False, "coverage_review_required": not fresh,
            "coverage_note": "Synthetic integration-test source only.", "monitor_enabled": False}


@pytest.fixture
def launch(tmp_path, monkeypatch):
    from kal_subah import api, portal_api, security
    cfg = Settings(aws=False, data_dir=tmp_path, local_admin_token="launch-test-local-token", bedrock_model_id="")
    service = Service(SQLiteStore(tmp_path / "launch.sqlite3"), cfg)
    for number in (1, 2):
        sid, source_id = f"school-{number}", f"source-{number}"
        service.store.put("SCHOOL", sid, {"id": sid, "name": "Synthetic " + sid,
                                          "district": "Test district", "state": "Test state",
                                          "source_ids": [source_id], "timezone": "Asia/Kolkata"}, 0)
        service.store.put("SOURCE", source_id, source_record(source_id, school_id=sid), 0)
    monkeypatch.setattr(api, "get_service", lambda: service)
    monkeypatch.setattr(portal_api, "get_service", lambda: service)
    monkeypatch.setattr(api, "settings", cfg)
    monkeypatch.setattr(security, "settings", cfg)
    with TestClient(api.app, base_url="http://localhost", raise_server_exceptions=False) as client:
        yield SimpleNamespace(service=service, client=client, api=api, portal_api=portal_api,
                              security=security, config=cfg,
                              local_headers={"X-Local-Admin": cfg.local_admin_token})
    service.store.db.close()


@pytest.fixture
def signed_launch(launch, monkeypatch):
    """Real JWT validation with only the JWKS network retrieval substituted."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cfg = SimpleNamespace(auth_mode="cognito", aws=True, region="ap-south-1", cognito_user_pool_id="ap-south-1_LAUNCH_TEST",
                          cognito_client_id="launch-test-client", local_admin_token="not-a-cloud-credential")
    monkeypatch.setattr(launch.security, "settings", cfg)
    jwks_client = Mock()
    jwks_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=private_key.public_key())
    monkeypatch.setattr(launch.security, "_jwks", lambda _url: jwks_client)

    def headers(subject="operator-1", *, reviewer=False):
        now = int(time.time())
        token = jwt.encode({"iss": f"https://cognito-idp.{cfg.region}.amazonaws.com/{cfg.cognito_user_pool_id}",
                            "sub": subject, "iat": now - 30, "exp": now + 300,
                            "token_use": "access", "client_id": cfg.cognito_client_id,
                            "cognito:groups": ["reviewers"] if reviewer else []},
                           private_key, algorithm="RS256", headers={"kid": "test-key"})
        return {"Authorization": "Bearer " + token}

    launch.headers = headers
    launch.operator = headers("operator-1", reviewer=True)
    launch.staff = headers("teacher-1")
    launch.outsider = headers("unrelated-parent")
    return launch


def grant(launch, role="publisher", school_id="school-1", subject="teacher-1"):
    current = launch.client.get("/api/admin/staff", params={"school_id": school_id}, headers=launch.operator)
    assert current.status_code == 200, current.text
    previous = next((g for g in current.json()["grants"] if g["user_sub"] == subject), None)
    response = launch.client.put(f"/api/admin/staff/{school_id}/{subject}", headers=launch.operator,
                                  json={"role": role, "active": True,
                                        "expected_version": previous["version"] if previous else 0,
                                        "review_note": "Synthetic test school authorization was checked."})
    assert response.status_code == 200, response.text
    return response.json()["grant"]


def revoke(launch, school_id="school-1", subject="teacher-1"):
    response = launch.client.get("/api/admin/staff", params={"school_id": school_id}, headers=launch.operator)
    assert response.status_code == 200
    current = next(g for g in response.json()["grants"] if g["user_sub"] == subject)
    response = launch.client.put(f"/api/admin/staff/{school_id}/{subject}", headers=launch.operator,
                                  json={"role": current["role"], "active": False,
                                        "expected_version": current["version"],
                                        "review_note": "Synthetic school access revoked before processing."})
    assert response.status_code == 200, response.text


def upload_body(source_id="source-1", *, raw=None, pdf=False):
    raw = TEXT.encode() if raw is None else raw
    return {"source_id": source_id, "filename": "school-notice.pdf" if pdf else "school-notice.txt",
            "content_type": "application/pdf" if pdf else "text/plain",
            "content_base64": base64.b64encode(raw).decode(), "confirm_authorized": True}


def upload(launch, *, source_id="source-1", headers=None, raw=None):
    response = launch.client.post("/api/staff/uploads", json=upload_body(source_id, raw=raw),
                                   headers=headers or launch.staff)
    assert response.status_code == 200, response.text
    return response.json()["document"]


def form(**changes):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    result = {"title": "Synthetic school arrangements", "reference": "API/001",
              "issued_date": (today - timedelta(days=1)).isoformat(),
              "effective_from": today.isoformat(), "effective_to": (today + timedelta(days=1)).isoformat(),
              "supporting_quote": "Class 4 will attend online tomorrow.", "supporting_page": 1,
              "rules": [{"field": "attendance", "value": "remote", "grades": [4], "activities": ["regular"],
                         "quote": "Class 4 will attend online tomorrow.", "page": 1}], "relations": []}
    result.update(changes)
    return result


def publication_body(document, **changes):
    result = {"form": form(), "expected_version": document["version"],
              "review_note": NOTE, "confirm_original_viewed": True}
    result.update(changes)
    return result


def authority_document(launch):
    source = source_record("authority-1")
    launch.service.store.put("SOURCE", "authority-1", source, 0)
    school = launch.service.store.get("SCHOOL", "school-1")
    school["source_ids"].append("authority-1")
    launch.service.store.put("SCHOOL", "school-1", school, school["version"])
    return launch.service.ingest_download("authority-1", download_result("https://school.example.org/authority.txt", TEXT), "operator-1")


def test_new_private_routes_enforce_the_real_local_token(launch):
    for path in ("/api/staff/context", "/api/staff/documents", "/api/admin/staff?school_id=school-1"):
        assert launch.client.get(path).status_code == 401
        assert launch.client.get(path, headers={"X-Local-Admin": "wrong"}).status_code == 401
        assert launch.client.get(path, headers=launch.local_headers).status_code == 200
    assert launch.client.post("/api/staff/uploads", json=upload_body()).status_code == 401


def test_signed_in_account_is_not_staff_and_cannot_manage_grants(signed_launch):
    launch = signed_launch
    response = launch.client.get("/api/staff/context", headers=launch.staff)
    assert response.status_code == 200
    assert response.json()["schools"] == []
    assert response.json()["can_manage_access"] is False
    assert launch.client.post("/api/staff/uploads", json=upload_body(), headers=launch.staff).status_code == 403
    assert launch.client.get("/api/admin/staff?school_id=school-1", headers=launch.staff).status_code == 403
    assert launch.client.put("/api/admin/staff/school-1/teacher-1", headers=launch.staff,
                              json={"role": "publisher", "review_note": NOTE}).status_code == 403
    assert launch.client.get("/api/staff/context", headers=launch.local_headers).status_code == 401


def test_upload_original_and_queue_are_scoped_to_the_granted_school(signed_launch):
    launch = signed_launch
    grant(launch)
    document = upload(launch)
    context = launch.client.get("/api/staff/context", headers=launch.staff).json()
    assert [s["id"] for s in context["schools"]] == ["school-1"]
    assert [s["id"] for s in context["sources"]] == ["source-1"]
    assert launch.client.post("/api/staff/uploads", json=upload_body("source-2"), headers=launch.staff).status_code == 403
    other = upload(launch, source_id="source-2", headers=launch.operator)
    listed = launch.client.get("/api/staff/documents", headers=launch.staff).json()["documents"]
    assert [d["id"] for d in listed] == [document["id"]]
    original_url = f"/api/staff/documents/{document['id']}/original"
    assert launch.client.get(original_url).status_code == 401
    assert launch.client.get(original_url, headers=launch.outsider).status_code == 403
    assert launch.client.get(f"/api/staff/documents/{other['id']}/original", headers=launch.staff).status_code == 403
    response = launch.client.get(original_url, headers=launch.staff)
    assert response.status_code == 200
    assert response.content == TEXT.encode()
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in response.headers["content-disposition"]


def _pdf_exact_size(size):
    filler = max(0, size - 500)
    for _ in range(8):
        writer, output = PdfWriter(), io.BytesIO()
        writer.add_blank_page(width=300, height=300)
        writer.add_metadata({"/Title": "X" * filler})
        writer.write(output)
        raw = output.getvalue()
        if len(raw) == size:
            return raw
        filler += size - len(raw)
    raise AssertionError("Could not construct the exact-size synthetic PDF fixture")


def test_http_upload_accepts_two_mib_but_not_larger_originals(signed_launch):
    launch = signed_launch
    grant(launch)
    original = _pdf_exact_size(MAX_UPLOAD_BYTES)
    response = launch.client.post("/api/staff/uploads", headers=launch.staff,
                                   json=upload_body(raw=original, pdf=True))
    assert response.status_code == 200, response.text
    document = response.json()["document"]
    assert document["status"] == "needs_ocr"
    assert (launch.config.data_dir / document["evidence_key"]).read_bytes() == original
    # At this size, one extra byte has the same base64 length. The binary cap
    # must therefore be enforced independently from the HTTP/schema cap.
    oversized = launch.client.post("/api/staff/uploads", headers=launch.staff,
                                    json=upload_body(raw=original + b" ", pdf=True))
    assert oversized.status_code == 400, oversized.text
    assert len(launch.service.store.list("DOCUMENT")) == 1


def test_http_body_limits_remain_small_outside_uploads(signed_launch):
    launch = signed_launch
    assert launch.client.post("/api/staff/uploads", headers=launch.staff, content=b"x" * 2_900_001).status_code == 413
    assert launch.client.post("/api/decisions", content=b"x" * 300_001).status_code == 413
    # A streaming body has no Content-Length; body inspection must also cap it.
    streamed = launch.client.post("/api/staff/uploads", headers=launch.staff,
                                    content=iter([b"x" * 1_500_000, b"x" * 1_500_000]))
    assert streamed.status_code == 413


def test_guided_operator_authority_review_requires_explicit_supported_school(signed_launch):
    launch = signed_launch
    document = authority_document(launch)
    url = f"/api/admin/documents/{document['id']}/preview-guided"
    assert launch.client.post(url, headers=launch.staff, json={"form": form(school_ids=["school-1"])}).status_code == 403
    missing_scope = launch.client.post(url, headers=launch.operator, json={"form": form()})
    assert missing_scope.status_code == 400, missing_scope.text
    wrong_scope = launch.client.post(url, headers=launch.operator, json={"form": form(school_ids=["school-2"])})
    assert wrong_scope.status_code == 400
    preview = launch.client.post(url, headers=launch.operator, json={"form": form(school_ids=["school-1"])})
    assert preview.status_code == 200, preview.text
    candidate = preview.json()["notice"]
    assert candidate["school_ids"] == ["school-1"]
    assert candidate["review_status"] == "pending"
    assert candidate["reviewed_at"] is None
    assert launch.service.store.list("NOTICE") == []
    published = launch.client.post(f"/api/admin/documents/{document['id']}/publish-guided", headers=launch.operator,
                                     json=publication_body(document, form=form(school_ids=["school-1"])))
    assert published.status_code == 200, published.text
    assert published.json()["notice"]["school_ids"] == ["school-1"]


def test_staff_cannot_reach_authority_document_through_school_routes(signed_launch):
    launch = signed_launch
    grant(launch)
    document = authority_document(launch)
    prefix = f"/api/staff/documents/{document['id']}"
    assert launch.client.get(prefix + "/original", headers=launch.staff).status_code == 403
    assert launch.client.post(prefix + "/preview", headers=launch.staff, json={"form": form()}).status_code == 403
    assert launch.client.post(prefix + "/publish", headers=launch.staff, json=publication_body(document)).status_code == 403


def test_invalid_quotes_do_not_publish_through_either_guided_route(signed_launch):
    launch = signed_launch
    grant(launch)
    document = upload(launch)
    bad_form = form()
    bad_form["rules"][0]["quote"] = "All pupils must attend before 05:00 every day."
    for suffix, headers in (("staff", launch.staff), ("admin", launch.operator)):
        route = f"/api/{suffix}/documents/{document['id']}/" + ("publish" if suffix == "staff" else "publish-guided")
        response = launch.client.post(route, headers=headers, json=publication_body(document, form=bad_form))
        assert response.status_code == 400, response.text
    assert launch.service.store.list("NOTICE") == []
    assert launch.service.store.get("DOCUMENT", document["id"])["status"] == "pending"


@pytest.mark.parametrize("confirmation", [False, 1, "true"])
def test_review_http_confirmation_requires_boolean_true(signed_launch, confirmation):
    launch = signed_launch
    grant(launch)
    document = upload(launch)
    for path in (f"/api/staff/documents/{document['id']}/publish",
                 f"/api/admin/documents/{document['id']}/publish-guided"):
        response = launch.client.post(path, headers=launch.operator,
                                       json=publication_body(document, confirm_original_viewed=confirmation))
        assert response.status_code == 422, response.text
    assert launch.service.store.list("NOTICE") == []


def test_submitter_cannot_publish_but_can_preview(signed_launch):
    launch = signed_launch
    grant(launch, role="submitter")
    document = upload(launch)
    prefix = f"/api/staff/documents/{document['id']}"
    assert launch.client.post(prefix + "/preview", headers=launch.staff, json={"form": form()}).status_code == 200
    assert launch.client.post(prefix + "/publish", headers=launch.staff, json=publication_body(document)).status_code == 403
    assert launch.client.post(prefix + "/reject", headers=launch.staff,
                               json={"expected_version": document["version"], "review_note": NOTE}).status_code == 403


def test_stale_document_version_returns_409_without_partial_publication(signed_launch):
    launch = signed_launch
    grant(launch)
    document = upload(launch)
    response = launch.client.post(f"/api/staff/documents/{document['id']}/transcribe", headers=launch.staff,
                                   json={"expected_version": document["version"], "review_note": NOTE,
                                         "text": TEXT + " Extra checked wording.", "confirm_original_viewed": True})
    assert response.status_code == 200, response.text
    response = launch.client.post(f"/api/staff/documents/{document['id']}/publish", headers=launch.staff,
                                   json=publication_body(document))
    assert response.status_code == 409, response.text
    assert launch.service.store.list("NOTICE") == []
    assert not any(a["action"] == "notice.approved" for a in launch.service.store.list("AUDIT"))


def queue_staff_ingest(launch, monkeypatch):
    grant(launch)
    monkeypatch.setattr(launch.portal_api, "_local_job", lambda *_: None)
    response = launch.client.post("/api/staff/ingest", headers=launch.staff,
                                   json={"source_id": "source-1", "url": "https://school.example.org/notice.txt"})
    assert response.status_code == 200, response.text
    job = launch.service.store.get("JOB", response.json()["job_id"])
    assert job["status"] == "queued"
    assert "access_token" not in json.dumps(job)
    assert "Authorization" not in json.dumps(job)
    return job


def test_revoked_queued_staff_ingest_never_fetches(signed_launch, monkeypatch):
    launch = signed_launch
    job = queue_staff_ingest(launch, monkeypatch)
    revoke(launch)
    fetch = Mock(side_effect=AssertionError("A revoked job must not fetch a source"))
    monkeypatch.setattr("kal_subah.service.download", fetch)
    with pytest.raises(PortalAccessError):
        launch.service.run_job(job)
    fetch.assert_not_called()
    assert launch.service.store.list("DOCUMENT") == []
    assert launch.service.store.get("JOB", job["id"])["status"] == "failed"
    assert launch.client.get(f"/api/staff/jobs/{job['id']}", headers=launch.staff).status_code == 403


def test_revocation_while_staff_document_is_fetching_prevents_storage(signed_launch, monkeypatch):
    launch = signed_launch
    job = queue_staff_ingest(launch, monkeypatch)

    def fetched_then_revoked(url, *_):
        revoke(launch)
        return download_result(url, TEXT)

    monkeypatch.setattr("kal_subah.service.download", fetched_then_revoked)
    with pytest.raises(PortalAccessError):
        launch.service.run_job(job)
    assert launch.service.store.list("DOCUMENT") == []
    assert launch.service.store.get("JOB", job["id"])["status"] == "failed"


def test_queue_results_do_not_expose_other_school_jobs_or_worker_payload(signed_launch, monkeypatch):
    launch = signed_launch
    job = queue_staff_ingest(launch, monkeypatch)
    response = launch.client.get(f"/api/staff/jobs/{job['id']}", headers=launch.staff)
    assert response.status_code == 200
    assert "payload" not in response.json()["job"]
    assert launch.client.get(f"/api/staff/jobs/{job['id']}", headers=launch.outsider).status_code == 403


def network_for_source(url, *_):
    if url.endswith("/circulars"):
        return download_result(url, '<html><a href="notice.txt">School arrangements</a></html>', "text/html")
    if url.endswith("/notice.txt"):
        return download_result(url, TEXT)
    raise AssertionError("Unexpected synthetic source request: " + url)


def test_completed_source_check_review_and_acknowledgement_reach_live_answer(signed_launch, monkeypatch):
    launch = signed_launch
    monkeypatch.setattr("kal_subah.service.download", network_for_source)
    checked = launch.client.post("/api/admin/sources/source-1/check", headers=launch.operator)
    assert checked.status_code == 200, checked.text
    job = launch.service.store.get("JOB", checked.json()["job_id"])
    assert job["status"] == "completed", job
    source = launch.service.store.get("SOURCE", "source-1")
    assert source["last_success_at"] == source["last_checked_at"]
    assert source["coverage_review_required"] is True
    document = launch.service.store.list("DOCUMENT")[0]
    published = launch.client.post(f"/api/admin/documents/{document['id']}/publish-guided", headers=launch.operator,
                                     json=publication_body(document))
    assert published.status_code == 200, published.text
    source = launch.service.store.get("SOURCE", "source-1")
    acknowledgement = launch.client.post("/api/admin/sources/source-1/acknowledge", headers=launch.operator,
                                          json={"expected_version": source["version"], "review_note": NOTE})
    assert acknowledgement.status_code == 200, acknowledgement.text
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    answer = launch.client.post("/api/decisions", json={"school_id": "school-1", "grade": 4, "date": today})
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "confirmed"
    assert answer.json()["attendance"] == "remote"
    assert answer.json()["coverage"]["status"] == "fresh"
    unrelated = launch.client.post("/api/decisions", json={"school_id": "school-1", "grade": 9, "date": today})
    assert unrelated.json()["attendance"] == "unknown"
    rows = launch.client.get("/api/readiness").json()["schools"]
    school = next(row for row in rows if row["id"] == "school-1")
    assert school["coverage_status"] == "fresh"
    assert school["reviewed_notice_count"] == 1


def test_public_readiness_reports_unknown_coverage_without_partnership_claims(launch):
    response = launch.client.get("/api/readiness")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["school_partnerships_claimed"] is False
    assert payload["service_scope"] == "Independent public-source pilot"
    assert all(row["coverage_status"] == "incomplete" for row in payload["schools"])
    assert all(row["reviewed_notice_count"] == 0 for row in payload["schools"])
    assert all(row["last_verified_at"] is None for row in payload["schools"])
    assert all(row["reasons"] for row in payload["schools"])
    assert response.headers["cache-control"] == "no-store"


def test_fresh_sources_without_relevant_notice_do_not_mean_school_is_open(launch):
    for source in launch.service.store.list("SOURCE"):
        source.update(source_record(source["id"], school_id=source["school_id"], fresh=True))
        launch.service.store.put("SOURCE", source["id"], source, source["version"])
    rows = launch.client.get("/api/readiness").json()["schools"]
    assert all(row["coverage_status"] == "fresh" and row["reviewed_notice_count"] == 0 for row in rows)
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    answer = launch.client.post("/api/decisions", json={"school_id": "school-1", "grade": 4, "date": today}).json()
    assert answer["status"] == "unknown"
    assert answer["attendance"] == "unknown"


def test_failed_check_preserves_prior_success_and_reports_stale_coverage(signed_launch, monkeypatch):
    launch = signed_launch
    source = launch.service.store.get("SOURCE", "source-1")
    source.update(source_record("source-1", school_id="school-1", fresh=True))
    launch.service.store.put("SOURCE", "source-1", source, source["version"])
    previous_success = source["last_success_at"]
    monkeypatch.setattr("kal_subah.service.download", Mock(side_effect=FetchError("Synthetic source outage")))
    response = launch.client.post("/api/admin/sources/source-1/check", headers=launch.operator)
    assert response.status_code == 200
    job = launch.service.store.get("JOB", response.json()["job_id"])
    assert job["status"] == "failed"
    current = launch.service.store.get("SOURCE", "source-1")
    assert current["last_success_at"] == previous_success
    assert current["status"] == "error"
    readiness = launch.client.get("/api/readiness").json()
    row = next(r for r in readiness["schools"] if r["id"] == "school-1")
    assert row["coverage_status"] == "stale"
    assert row["sources"][0]["fresh"] is False


def test_mutation_actor_cannot_be_selected_in_upload_or_review_body(signed_launch):
    launch = signed_launch
    grant(launch)
    response = launch.client.post("/api/staff/uploads", headers=launch.staff,
                                   json={**upload_body(), "actor": "principal"})
    assert response.status_code == 422
    document = upload(launch)
    response = launch.client.post(f"/api/staff/documents/{document['id']}/publish", headers=launch.staff,
                                   json={**publication_body(document), "actor": "principal"})
    assert response.status_code == 422
    assert launch.service.store.list("NOTICE") == []


def test_guided_http_form_preserves_verified_routine_weekdays(signed_launch):
    launch = signed_launch
    grant(launch)
    source = launch.service.store.get("SOURCE", "source-1")
    source.update(source_record("source-1", school_id="school-1", fresh=True))
    launch.service.store.put("SOURCE", "source-1", source, source["version"])
    text = ("[Page 1]\nSynthetic verified term timetable. "
            "Class 4 attends physically on the selected timetable weekday. "
            "The listed term end is explicit; other weekdays require their own instructions.")
    document = upload(launch, raw=text.encode())
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    routine = form(notice_type="routine", reference="API/TERM/001",
                   supporting_quote="Class 4 attends physically on the selected timetable weekday.",
                   effective_to=(today + timedelta(days=7)).isoformat(),
                   rules=[{"field": "attendance", "value": "physical", "grades": [4], "activities": ["regular"],
                           "weekdays": [today.weekday()],
                           "quote": "Class 4 attends physically on the selected timetable weekday.", "page": 1}])
    response = launch.client.post(f"/api/staff/documents/{document['id']}/publish", headers=launch.staff,
                                   json=publication_body(document, form=routine))
    assert response.status_code == 200, response.text
    assert response.json()["notice"]["notice_type"] == "routine"
    assert response.json()["notice"]["rules"][0]["weekdays"] == [today.weekday()]
    request = {"school_id": "school-1", "grade": 4, "date": today.isoformat()}
    assert launch.client.post("/api/decisions", json=request).json()["attendance"] == "physical"
    request["date"] = (today + timedelta(days=1)).isoformat()
    assert launch.client.post("/api/decisions", json=request).json()["attendance"] == "unknown"


def test_authority_document_cannot_be_published_as_a_routine_timetable(signed_launch):
    launch = signed_launch
    document = authority_document(launch)
    routine = form(notice_type="routine", school_ids=["school-1"])
    routine["rules"][0]["weekdays"] = [0, 1, 2, 3, 4]
    response = launch.client.post(f"/api/admin/documents/{document['id']}/publish-guided", headers=launch.operator,
                                   json=publication_body(document, form=routine))
    assert response.status_code == 400, response.text
    assert launch.service.store.list("NOTICE") == []
