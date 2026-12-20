from unittest.mock import Mock
import pytest
from kal_subah.bedrock_ai import answer_parent_question, validated_phrases
from kal_subah.settings import Settings


@pytest.mark.parametrize("question", ["Does my Class 3 child have school tomorrow?",
                                      "What about exams tomorrow?", "Class 4 tomorrow?", "Delhi primary online replay"])
def test_no_silent_replay_or_arbitrary_school(question):
    service = Mock(config=Settings())
    service.store.list.return_value = [{"id": "other", "name": "Other School"}]
    result = answer_parent_question(service, {"question": question})
    assert result["mode"] == "live" and not result["scenario_id"]
    service.decide.assert_not_called()


@pytest.mark.parametrize("raw", ['["Attend in person."]', '["Join remotely at 9 AM."]', "[]", "untrusted"])
def test_reject_invented_or_incomplete_answers(raw):
    with pytest.raises(ValueError):
        validated_phrases(raw, [{"attendance": "remote", "status": "confirmed"}])


def test_two_children():
    rows = [dict(status="confirmed", attendance=a) for a in ("remote", "physical")]
    assert validated_phrases('["Join remotely.","Attend in person."]', rows)[1] == "Attend in person."
