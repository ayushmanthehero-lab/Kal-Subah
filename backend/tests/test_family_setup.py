"""Family onboarding and automatic drafts, with no external services."""
import json
from unittest.mock import Mock, patch

import pytest

from kal_subah.family_setup import family_preview
from kal_subah.fixtures import MAMS, get_schools
from kal_subah.service import Service
from kal_subah.settings import Settings


@pytest.fixture()
def service(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    config = Settings(aws=False, vercel=False, auto_draft=True,
                      bedrock_model_id="global.amazon.ergo-1.0", bedrock_region="ap-south-1")
    svc = Service(Mock(), config)
    svc.store.list.return_value = get_schools()
    svc.enqueue = Mock()
    svc.store.get.return_value = dict(origin="official_website", status="pending",
                                      text="School circular", version=3)
    return svc


@patch("kal_subah.family_setup.converse_bedrock")
def test_preview_only_reads_registry(bedrock, service):
    message = "Aru in class IV and Ani in class nine. Both go to MAMS."
    bedrock.return_value = (json.dumps({"children": [
        dict(alias="Aru", grade_text="class IV", school_text="MAMS"),
        dict(alias="Ani", grade_text="class nine", school_text="MAMS")]}), {})
    result = family_preview(service, message)
    assert result == {"engine": "amazon_bedrock", "children": [
        dict(alias="Aru", grade=4, school_id=MAMS), dict(alias="Ani", grade=9, school_id=MAMS)]}
    assert json.loads(bedrock.call_args.args[1]) == {"message": message}
    assert [call[0] for call in service.store.method_calls] == ["list"]


@patch("kal_subah.family_setup.converse_bedrock")
def test_never_guess_from_age_or_model(bedrock, service):
    bedrock.return_value = ('{"children":[{"alias":"Aru","grade_text":"9","school_text":"MAMS"}]}', {})
    child = family_preview(service, "Aru, age 9 at Other Academy")["children"][0]
    assert child == dict(alias="Aru", grade=None, school_id=None)


@pytest.mark.parametrize("bad", ["broken", '{"children":[]}', '{"children":[{"grade":4}]}', None])
@patch("kal_subah.family_setup.converse_bedrock")
def test_recovery_from_model_failure(bedrock, service, bad):
    if bad is None:
        bedrock.side_effect = TimeoutError()
    else:
        bedrock.return_value = (bad, {})
    result = family_preview(service, "Aru is in Class 4 and Ani is in Class 9. Both go to MAMS.")
    assert result["engine"] == "fallback"
    assert result["children"] == [dict(alias="Aru", grade=4, school_id=MAMS),
                                  dict(alias="Ani", grade=9, school_id=MAMS)]


@pytest.mark.parametrize("contact", ["0123456789", "a@example.com", "https://example.com"])
@patch("kal_subah.family_setup.converse_bedrock")
def test_contacts_rejected_before_inference(bedrock, service, contact):
    with pytest.raises(ValueError):
        family_preview(service, "Aru class 4 " + contact)
    bedrock.assert_not_called()


def test_ambiguous_school_requires_selection(service):
    service.config = Settings(bedrock_model_id="")
    service.store.list.return_value.append({"name":"Maharaja Agrasen Model School, South", "id":"south"})
    assert family_preview(service, "Aru class 4 at MAMS")["children"][0]["school_id"] is None


def test_new_official_notice_can_queue_draft(service):
    service._queue_draft("doc")
    service.enqueue.assert_called_once_with("auto_extract", {"document_id": "doc", "version": 3})


@pytest.mark.parametrize("change", [dict(origin="upload"), dict(candidate={"title":"old"}),
                                    dict(text=""), dict(status="approved"), dict(replaced_by="other")])
def test_do_not_draft_ineligible_documents(service, change):
    service.store.get.return_value.update(change)
    service._queue_draft("doc")
    service.enqueue.assert_not_called()


def test_stale_draft_cannot_change_newer_version(service):
    assert service.draft_candidate("doc", auto_version=2) == service.store.get.return_value
    service.store.put.assert_not_called()


def test_disable_drafting(service):
    service.config = Settings(auto_draft=False, bedrock_model_id="global.amazon.ergo-1.0")
    service._queue_draft("doc")
    service.enqueue.assert_not_called()


def test_shared_classes_without_names(service):
    service.config = Settings(bedrock_model_id="")
    preview = family_preview(service, "Classes 4 and 9 at MAMS")
    assert preview["children"] == [dict(alias="", grade=g, school_id=MAMS) for g in (4,9)]


@patch("kal_subah.bedrock_ai.converse_bedrock")
def test_automatic_draft_stays_pending_and_is_not_repeated(bedrock, tmp_path):
    import hashlib
    from kal_subah.acquisition import Download
    from kal_subah.repository import SQLiteStore
    from kal_subah.fixtures import DOE, _jan14_notice

    store = SQLiteStore(":memory:")
    svc = Service(store, Settings(aws=False, vercel=False, auto_draft=True, data_dir=tmp_path,
                                  bedrock_model_id="global.amazon.ergo-1.0"))
    svc.seed()
    body = b"School circular. All classes will be held in Physical mode. No school will start before 9 a.m."
    file = Download("https://www.edudel.nic.in/example.txt", body, "text/plain", hashlib.sha256(body).hexdigest())
    proposed = _jan14_notice()
    proposed["review_status"] = "approved"
    def fake_model(system, prompt, *args, **kwargs):
        doc_id = json.loads(prompt)["fixed_metadata"]["document_id"]
        return json.dumps(proposed).replace(proposed["document_id"], doc_id), {}
    bedrock.side_effect = fake_model
    try:
        doc = svc.ingest_download(DOE, file)
        assert doc["status"] == "pending"
        assert doc["candidate"]["review_status"] == "pending"
        assert doc["candidate"]["reviewed_at"] is None
        assert store.list("NOTICE") == []
        svc.ingest_download(DOE, file)
        bedrock.assert_called_once()
    finally:
        store.db.close()



def test_matching_school_with_locality(service):
    from kal_subah.family_setup import match_school
    schools = get_schools()
    schools.append({"name":"Maharaja Agrasen Model School, South", "id":"south"})
    assert match_school("MAMS",schools) is None
    assert match_school("MAMS Pitampura",schools)==MAMS
    assert match_school("MAMS South",schools)=="south"
    assert match_school("School not listed",schools) is None


@patch("kal_subah.worker.process_changes")
def test_local_monitor_only_checks_opted_in_and_due(changes,service):
    from datetime import datetime,timezone
    from kal_subah.worker import local_tick
    now=datetime.now(timezone.utc)
    service.config.local_monitor=True
    due=dict(id="one",monitor_enabled=True,version=1)
    service.store.list.return_value=[due,dict(id="two",monitor_enabled=False),
                                     dict(id="three",monitor_enabled=True,last_checked_at=now.isoformat())]
    service.store.get.return_value=due
    local_tick(service,now)
    service.enqueue.assert_called_once_with("check",{"source_id":"one"})
    changes.assert_called_once_with(service)
    service.config.local_monitor=False
    local_tick(service,now)
    assert service.enqueue.call_count==1
