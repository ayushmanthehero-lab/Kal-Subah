from unittest.mock import Mock, patch

import pytest
from kal_subah.bedrock_ai import (_parse_date, _parse_grades, _match_school,
                                    converse_bedrock, answer_parent_question)
from kal_subah.settings import Settings
from kal_subah.notifications import _detail


def test_dates_and_classes():
    assert _parse_date("18 December 2026", "2026-03-17") == "2026-12-18"
    assert _parse_grades("classes 3 and 9") == [3, 9]
    assert _parse_grades("Class 4, 8") == [4, 8]
    with pytest.raises(ValueError):
        _parse_date("2026-02-30", None)
    with pytest.raises(ValueError):
        _parse_grades("class 13")


def test_ambiguous_school():
    with pytest.raises(ValueError):
        _match_school("lotus", [{"id":"east","name":"Lotus East"}, {"id":"west","name":"Lotus West"}])
    assert _match_school("for example", [{"id":"example-school","name":"Example School synthetic"}]) is None


def test_time_changes():
    a = dict(headline="School", start_time="09:00", earliest_start="08:30")
    assert "09:00" in _detail(a) and "Not before 08:30" in _detail(a)
    assert _detail(a) != _detail(dict(a, start_time="10:00"))


def test_mumbai_ergo():
    cfg = Settings(aws=True, bedrock_model_id="global.amazon.ergo-1.0", bedrock_region="ap-south-1")
    with patch("boto3.client") as client:
        client.return_value.converse.return_value = {"output":{"message":{"content":[{"reasoningContent":{}},{"text":"ok"}]}}}
        assert converse_bedrock("system", "test", cfg, max_tokens=512, read_timeout=45)[0] == "ok"
        assert client.call_args.kwargs["region_name"] == "ap-south-1"
        assert client.call_args.kwargs["config"].read_timeout <= 20
        sent = client.return_value.converse.call_args.kwargs
        assert sent["modelId"] == "global.amazon.ergo-1.0"
        assert sent["inferenceConfig"] == {"maxTokens":8192}


def test_profile_disagreement():
    service = Mock()
    service.store.list.return_value = []
    with pytest.raises(ValueError):
        answer_parent_question(service, {"question":"Aarav class 9 tomorrow", "profiles":[
            {"school_id":"mams-delhi","alias":"Aarav","grade":3}]})
    service.decide.assert_not_called()


@pytest.mark.parametrize("phrases,expected", [
    ('["Join remotely.","Attend in person."]', "amazon_bedrock"),
    ('["Attend in person.","Join remotely."]', "local_fallback"),
])
def test_actual_replay_decisions_with_mocked_model(tmp_path, phrases, expected):
    from kal_subah.repository import SQLiteStore
    from kal_subah.service import Service
    store = SQLiteStore(tmp_path/"mock.sqlite3")
    service = Service(store, Settings(aws=False, vercel=False, bedrock_model_id="global.amazon.ergo-1.0"))
    try:
        service.seed()
        with patch("kal_subah.bedrock_ai.converse_bedrock", return_value=(phrases,{})):
            answer = answer_parent_question(service, dict(question="Compare both children",
                mode="replay", scenario_id="delhi-primary-online"))
        assert [d["attendance"] for d in answer["decisions"]] == ["remote","physical"]
        assert answer["engine"] == expected
    finally:
        store.db.close()


def test_concurrent_first_load(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from kal_subah import service
    monkeypatch.setattr(service, "settings", Settings(data_dir=tmp_path, aws=False, vercel=False, store_backend="sqlite"))
    service._cached_service.cache_clear()
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            instances = list(pool.map(lambda _: service.get_service(), range(20)))
        assert len({id(instance) for instance in instances}) == 1
        assert len(instances[0].store.list("SCHOOL")) >= 2
        instances[0].store.db.close()
    finally:
        service._cached_service.cache_clear()


def test_deployed_health_and_preflight():
    import io
    import json
    from scripts.cloud_check import verify

    def respond(req, timeout):
        origin = "https://school.vercel.app"
        payload = {"/api/health":{"status":"ok"},
                   "/api/config":{"auth_mode":"cognito","region":"ap-south-1","features":{"bedrock":True}},
                   "/api/schools":{"schools":[{"id":"school"}]},
                   "/api/ask":{"mode":"replay","engine":"amazon_bedrock","ai_fallback":False,
                               "decisions":[{"attendance":"remote"},{"attendance":"physical"}]}}[req.selector]
        stream = io.BytesIO(json.dumps(payload).encode())
        stream.headers = {"access-control-allow-origin":origin,"access-control-allow-methods":"POST",
                          "access-control-allow-headers":"content-type"}
        return stream

    with patch("urllib.request.urlopen", side_effect=respond) as mocked:
        verify("https://api.example.com","https://school.vercel.app")
        assert any(call.args[0].get_method()=="OPTIONS" for call in mocked.call_args_list)
