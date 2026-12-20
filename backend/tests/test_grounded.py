"""Exercise the live pipeline using isolated records and a simulated Converse endpoint."""
from datetime import date, timedelta
import json

import pytest

from kal_subah import bedrock_ai as ai
from kal_subah.fixtures import _evidence, _notice, _rule
from kal_subah.repository import SQLiteStore
from kal_subah.service import Service, utcnow
from kal_subah.settings import Settings


@pytest.fixture
def app(tmp_path,monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK",raising=False)
    s=Service(SQLiteStore(tmp_path/"cases.sqlite3"),Settings(
        data_dir=tmp_path,aws=False,vercel=False,bedrock_model_id="global.amazon.ergo-1.0"))
    s.seed()
    for src in s.store.list("SOURCE"):
        now=utcnow()
        src.update(status="healthy",last_success_at=now,last_checked_at=now,
                   coverage_review_required=False,pending_review=False)
        s.store.put("SOURCE",src["id"],src,src["version"])
    yield s
    s.store.db.close()


def put(s,key,text,rules,authority=False,day="2026-12-20"):
    source="delhi-doe" if authority else "mams-circulars"
    host="www.edudel.nic.in" if authority else "agrasenschool.com"
    doc_id="doc-"+key
    url=f"https://{host}/{key}.pdf"
    ev=_evidence(source,doc_id,url,text)
    notice=_notice(key,source,doc_id,key,key,"2026-01-01",day,day,"2026-01-01T12:00:00+05:30",
                   [_rule("rule-"+str(i),field,value,ev,grades,[activity])
                    for i,(field,value,grades,activity) in enumerate(rules)],
                   [] if authority else ["mams-delhi"])
    s.store.put("DOCUMENT",doc_id,dict(id=doc_id,text=text,status="approved",url=url,
                origin="official_website",source_id=source),0)
    s.store.put("NOTICE",key,notice,0)


def ask(s,q="Does Aru have school tomorrow?",grade=4,profiles=None):
    return ai.answer_parent_question(s,dict(question=q.replace("tomorrow","on 2026-12-20"),
           profiles=profiles or [dict(alias="Aru",school_id="mams-delhi",grade=grade)],date="2026-12-20"))


def fake(monkeypatch,mutate=None,accept=True):
    calls=[]
    def invoke(prompt,raw,config,**kw):
        data=json.loads(raw)
        calls.append(data)
        if len(calls)==1:
            replies=[]
            for c in data["cases"]:
                text={"physical":"Attendance is in person.","remote":"Classes are online.",
                      "closed":"Regular classes are closed.","unknown":"Attendance is unconfirmed."}[c["attendance"]]
                if c["status"]=="conflict":
                    text="The instructions conflict. Please check with the school."
                if data["topic"]=="hours":
                    text="Usual hours are 7:50 am to 2:05 pm. Check the date separately."
                replies.append(dict(id=c["id"],attendance=c["attendance"],status=c["status"],
                                    text=text,cite=[c["facts"][0]["id"]]+c["required"]))
            if mutate:
                mutate(replies)
            return json.dumps(dict(answers=replies)),{"inputTokens":12}
        return json.dumps(dict(checks=[dict(id=c["id"],supported=accept,responsive=True,safe=True)
                         for c in data["cases"]])),{"inputTokens":7}
    monkeypatch.setattr(ai,"converse_bedrock",invoke)
    return calls


def test_multiple_issuers_and_privacy(app,monkeypatch):
    put(app,"order","Grade four goes online.",[("attendance","remote",[4],"regular")],True)
    put(app,"hours","Online lessons start at 09:30.",[("start_time","09:30",[4],"regular")])
    calls=fake(monkeypatch)
    r=ask(app,"Does Aru travel on 2026-12-20? Contact me at sample@example.org.")
    assert r["engine"]=="amazon_bedrock" and r["verification"]=="passed"
    assert r["usage"]["inputTokens"]==19
    assert "travel" in calls[0]["question"]
    assert "Aru" not in str(calls) and "sample@example.org" not in str(calls)
    assert len({e["url"] for e in r["proof"] if e["kind"]=="notice"})==2
    assert r["decisions"][0]["start_time"]=="09:30"


def test_class_closure_and_exam_are_independent(app,monkeypatch):
    put(app,"school","Regular classes closed. Exams in person.",[
        ("attendance","closed",[10],"regular"),("attendance","physical",[10],"exam")])
    calls=fake(monkeypatch)
    r=ask(app,"Are regular classes and exams both on?",10)
    assert r["engine"]=="amazon_bedrock"
    assert [(x["activity"],x["attendance"]) for x in calls[0]["cases"]]==[("exam","physical"),("regular","closed")]
    assert len(r["labels"])==2


def test_conflicting_sources(app,monkeypatch):
    put(app,"remote","Online classes.",[("attendance","remote",[4],"regular")],True)
    put(app,"inperson","Physical classes.",[("attendance","physical",[4],"regular")])
    calls=fake(monkeypatch)
    r=ask(app)
    assert r["verification"]=="passed" and "disagree" in r["warning"]
    assert calls[0]["cases"][0]["status"]=="conflict"
    assert len(calls[0]["cases"][0]["required"])==2


@pytest.mark.parametrize("bad",[
    lambda a:a.clear(),lambda a:a[0].update(cite=["C2.1"]),
    lambda a:a[0].update(attendance="closed"),lambda a:a[0].update(text="Arrive at 10:12."),
    lambda a:a[0].update(text="School is open tomorrow."),
    lambda a:a[0].update(text="Visit https://untrusted.example/"),
    lambda a:a[0].update(cite=[]),lambda a:a.append(a[0])])
def test_reject_before_display(app,monkeypatch,bad):
    calls=fake(monkeypatch,bad)
    r=ask(app)
    assert len(calls)==1 and r["ai_fallback"] and r["engine"]!="amazon_bedrock"
    assert "untrusted" not in r["answer"] and "10:12" not in r["answer"]


def test_audit_veto(app,monkeypatch):
    calls=fake(monkeypatch,lambda a:a[0].update(text="There is a picnic."),False)
    r=ask(app)
    assert len(calls)==2 and "picnic" not in r["answer"] and r["ai_fallback"]


def test_public_drafts_discovery_only(app,monkeypatch):
    for k in ["staff_upload","official_website"]:
        app.store.put("DOCUMENT",k,dict(id=k,text="Winter holidays "+k,status="pending",
                      source_id="mams-circulars",origin=k,url="https://agrasenschool.com/sample.pdf"),0)
    calls=fake(monkeypatch)
    r=ask(app,"Are winter holidays coming up?")
    assert r["verification"]=="passed" and len(calls[0]["discovery"])==1
    assert "staff_upload" not in str(calls) and "official_website" not in str(calls[1])
    assert "official_website" not in str(r)


def test_general_hours_use_published_reference(app,monkeypatch):
    calls=fake(monkeypatch)
    r=ask(app,"What are our normal school timings?")
    assert r["engine"]=="amazon_bedrock" and "7:50" in r["answer"]
    assert any(f["kind"]=="hours" for f in r["proof"])


def test_changes_during_inference_discard_answer(app,monkeypatch):
    def change(_):
        src=app.store.get("SOURCE","delhi-doe")
        src.update(status="error")
        app.store.put("SOURCE",src["id"],src,src["version"])
    fake(monkeypatch,change)
    with pytest.raises(ValueError,match="changed while answering"):
        ask(app)


def test_timeout_no_retries_in_handler(app,monkeypatch):
    def fail(*args,**kwargs):
        raise TimeoutError("sensitive information")
    monkeypatch.setattr(ai,"converse_bedrock",fail)
    r=ask(app)
    assert r["ai_fallback"] and "sensitive information" not in str(r)


def test_wrong_mode_even_with_matching_status_fields(app,monkeypatch):
    put(app,"closed","Closed for class four.",[("attendance","closed",[4],"regular")])
    calls=fake(monkeypatch,lambda a:a[0].update(text="Please attend in person."))
    r=ask(app)
    assert len(calls)==1 and r["ai_fallback"] and "Please attend" not in r["answer"]


def test_lower_bound_is_not_exact_start(app,monkeypatch):
    put(app,"bound","Physical classes no earlier than 09:00.",
        [("attendance","physical",[4],"regular"),("earliest_start","09:00",[4],"regular")])
    calls=fake(monkeypatch,lambda a:a[0].update(text="Classes start at 09:00."))
    r=ask(app)
    assert len(calls)==1 and r["ai_fallback"] and "Classes start at" not in r["answer"]


def test_no_cross_child_citation(app,monkeypatch):
    profiles=[dict(alias="Aru",grade=4,school_id="mams-delhi"),
              dict(alias="Ani",grade=9,school_id="mams-delhi")]
    calls=fake(monkeypatch,lambda a:a[1].update(cite=["C1.1"]))
    r=ask(app,"What about my children?",profiles=profiles)
    assert len(calls)==1 and r["ai_fallback"]


def test_holiday_search_returns_validated_scoped_hit(app,monkeypatch):
    monkeypatch.setattr(ai,"_ist_today",lambda:date(2026,12,19))
    put(app,"winter-holiday","Winter holiday for Grade 4.",[("attendance","closed",[4],"regular")])
    calls=fake(monkeypatch,lambda a:a[0].update(text="A winter holiday is listed for 2026-12-20."))
    r=ask(app,"Upcoming winter holidays?")
    assert r["verification"]=="passed" and "2026-12-20" in r["answer"]
    assert any(f["kind"]=="search_result" for f in r["proof"])
    assert "discovery" not in calls[1]


def test_no_model_invocation_in_preview(app,monkeypatch):
    from dataclasses import replace
    app.config=replace(app.config,bedrock_model_id="")
    calls=fake(monkeypatch)
    r=ask(app,"What are their regular school timings?")
    assert not calls and r["engine"]=="local_reference" and "7:50" in r["answer"]

@pytest.mark.parametrize("question",["What are their regular school timings?", "Are there any upcoming winter holidays?"])
def test_information_without_travel_warning(app,monkeypatch,question):
    monkeypatch.setattr(ai,"_ist_today",lambda: date(2026,12,19))
    fake(monkeypatch)
    r=ask(app,question)
    assert "warning" not in r
    if "winter" in question:
        assert "1 to 15 January 2027" in r["answer"]
        assert any("220WorkingDays" in x["url"] for x in r["references"])
        assert "1 to 15 January" not in ask(app,"Winter holidays on 2026-12-20?")["answer"]

def test_check_diagnostics():
    from kal_subah.grounded import failure_reason
    err=ValueError("Unsupported claim")
    assert "Unsupported claim" in failure_reason(err,local=True)
    assert "Unsupported claim" not in failure_reason(err)
    assert "private" not in failure_reason(ValueError("private"),local=True)

@pytest.mark.parametrize("question,proposal,passed",[
    ("Does Aru have school tomorrow?", "We cannot confirm whether school is open. No reviewed notice applies.", True),
    ("Does Aru have school tomorrow?", "We cannot confirm whether school is open. Attend in person.", False),
    ("Does Aru have school tomorrow?", "School is closed.", False),
    ("What are the latest circulars from my children's school?", "No verified circulars from 2026-11-20 to 2026-12-19.", True),
    ("What are the latest circulars from my children's school?", "No verified circulars from 20 November 2026 to 19 December 2026.", True),
    ("What are the latest circulars from my children's school?", "No verified circulars from 2026-11-22 to 2026-12-19.", False),
    ("What are the latest circulars from my children's school?", "Circular 57 from 2026-11-20 to 2026-12-19.", False),
])
def test_scope_and_uncertainty(app,monkeypatch,question,proposal,passed):
    monkeypatch.setattr(ai,"_ist_today",lambda:date(2026,12,19))
    calls=fake(monkeypatch,lambda a:a[0].update(text=proposal))
    r=ask(app,question)
    assert (r["verification"]=="passed")==passed
    if passed:
        audited=calls[1]["cases"][0]["proposal"]["text"]
        assert audited in r["answer"] and audited!=proposal
    else:
        assert len(calls)==1 and proposal not in r["answer"]

def test_shared_text_keeps_both_sources(app,monkeypatch):
    fake(monkeypatch)
    r=ask(app,"Do both my children have school tomorrow?",profiles=[dict(alias=n,grade=g,school_id="mams-delhi") for n,g in [("Aru",4),("Ani",9)]])
    assert r["answer"].count("Attendance is unconfirmed.")==1
    assert all(k in r["answer"] for k in ["Aru","Ani","[C1.1]","[C2.1]"])
