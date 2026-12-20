"""School-year plans stay scoped, subordinate to dated notices and outside official decisions."""
import pytest
from datetime import date
from pydantic import ValidationError
from kal_subah.schedules import Timetable,plan
from kal_subah.calendar_sources import school_plans
from kal_subah.bedrock_ai import answer_parent_question
from test_multi_school import net,local

MON="2026-12-21"
SCHOOL="mams-delhi"
BASE=dict(first="2026-04-01",last="2027-03-31",days=[1,2,3,4,5],start="08:15",end="14:20",entries=[])
D=dict(school_id=SCHOOL,grade=4,date=MON,status="unknown",activity="regular")
def event(kind,**kw):
    return dict(dict(grade=4,day=MON,kind=kind,quote=kind+" for Class 4",url="https://agrasenschool.com/notice"),**kw)
def doc(text,kind="Timings",**kw):
    return dict(text=text,url="https://example.org/calendar",kind=kind,title="School calendar",**kw)


def test_no_default_by_weekday_or_published_hours():
    p=plan(D,{})
    assert p["kind"]=="conditional" and "7:50 am" in p["text"] and len(p["sources"])==3
    assert plan(dict(D,school_id="elsewhere"),{}) is None
    assert plan(dict(D,date="2026-12-20"),{})["kind"]=="missing"
    assert plan(dict(D,date="2027-04-01"),{},BASE)["kind"]=="expired"
    assert plan(dict(D,date="2027-12-25"),{}) is None


def test_timetable_and_calendar():
    assert "8:15 am" in plan(D,{},BASE)["text"]
    assert plan(dict(D,date="2026-12-20"),{},BASE)["kind"]=="off"
    assert plan(dict(D,date="2026-12-25"),{},BASE)["kind"]=="closed"
    assert plan(dict(D,date="2026-12-25",school_id="dps-rkp"),{},BASE)["kind"]=="scheduled"
    t=dict(BASE,entries=[["closed","2026-12-20",MON],["exam",MON,MON]])
    assert plan(D,{},t)["kind"]=="closed"
    assert plan(dict(D,activity="exam"),{},t)["kind"]=="exam"
    assert "exam" in plan(dict(D,activity="exam"),{},BASE)["text"]
    assert plan(dict(D,date="2026-12-22"),{},t)["kind"]=="scheduled"
    assert plan(D,{},dict(BASE,entries=[["closed",MON,MON],["working",MON,MON]]))["kind"]=="hold"


@pytest.mark.parametrize("kind",["remote","closed","hybrid","physical","timing"])
def test_dated_change_wins(kind):
    p=plan(D,dict(events=[event(kind)]),BASE)
    assert p["kind"]=="notice" and "8:15" not in p["text"]
    assert plan(D,dict(events=[event(kind,grade=3)]),BASE)["kind"]=="scheduled"
    assert plan(D,dict(events=[event(kind,day="2026-12-22")]),BASE)["kind"]=="scheduled"
    assert plan(D,dict(events=[event(kind,conflict=True)]),BASE)["kind"]=="hold"
    assert plan(dict(D,status="confirmed"),{},BASE) is None
    assert plan(dict(D,status="conflict"),{},BASE)["kind"]=="hold"
    assert plan(dict(D,reasons=[dict(code="physical_classes_prohibited")]),{},BASE)["kind"]=="hold"


@pytest.mark.parametrize("bad",[dict(days=[0]),dict(days=[True]),dict(days=[1,1]),dict(start="25:00"),
     dict(first="2026-02-30"),dict(last="2028-01-01"),dict(days=[]),
     dict(entries=[["closed","2026-04-10","2026-04-01"]]),dict(entries=[["closed","2027-03-31","2027-04-02"]]),
     dict(entries=[["open",MON,MON]]),dict(url="https://example.org")])
def test_bad_inputs(bad):
    with pytest.raises(ValidationError):
        Timetable.model_validate(dict(BASE,**bad))


def test_ingested_school_timetable():
    s="Academic year 2026-27\nClass IV regular classes Monday to Friday 08:00 to 13:45"
    entries=school_plans(doc(s))
    assert entries[0]["days"]==[1,2,3,4,5] and entries[0]["grades"]==[4]
    assert "8:00 am" in plan(D,dict(plans=entries))["text"]
    assert plan(dict(D,grade=9),dict(plans=entries))["kind"]!="scheduled"
    assert not school_plans(doc(s,ocr=True))
    assert not school_plans(doc(s.replace("2026-27","")))
    assert not school_plans(doc(s.replace("regular classes","fee counter")))
    assert not school_plans(doc(s+"\n2024-25"))
    assert not school_plans(doc(s.replace("Class IV","Class IV-A")))
    table=dict(section="Class IV weekly timetable",rows=[["Day","1","2"],["Monday","English","Maths"],["Friday","Holiday",""]])
    assert school_plans(doc("Class IV timetable 2026-27",tables=[table]))[0]["days"]==[1]


def test_calendar_scan_and_conflict():
    p=school_plans(doc("Classes IV to VI winter break 21 December 2026 to 3 January 2027","Calendar"))
    assert p[0]["last"]=="2027-01-03"
    assert plan(D,dict(plans=p),BASE)["kind"]=="closed"
    assert plan(dict(D,grade=9),dict(plans=p),BASE)["kind"]=="scheduled"
    assert not school_plans(doc("Class IV holiday homework 21 December 2026","Calendar"))
    assert not school_plans(doc("Class IV tentative holiday on 2026-12-21","Calendar"))


def test_questions_in_same_family(net,monkeypatch):
    monkeypatch.setattr("kal_subah.bedrock_ai._ist_today",lambda:date(2026,12,20))
    kids=[dict(alias=a,grade=4,school_id=SCHOOL,timetable=dict(BASE,days=days)) for a,days in [("Aru",[1,3]),("Sam",[2,4])]]
    def ask(q,profiles=kids):
        return answer_parent_question(net.service,dict(question=q,profiles=profiles))
    d=ask("Does Class 4 at MAMS has school tomorrow?")
    assert d["date"]==MON and "8:15 am" in d["answer"]
    assert [i["plan"]["kind"] for i in d["decisions"]]==["scheduled","off"]
    assert all(r["status"]=="unknown" and r["attendance"]=="unknown" for r in d["decisions"])
    assert "8:15 am" not in ask("Does Sam have school on Monday?")["answer"]
    assert "No regular classes planned" in ask("Do we have school on 25 December 2026?")["answer"]
    assert "Christmas" in ask("Any upcoming holidays?")["answer"]
    assert "Christmas" in ask("Is December 25 a holiday for Class IV at MAMS?")["answer"]
    assert "Wed, 23 Dec 2026" in ask("When is Sam's next school day?",[dict(kids[1],timetable=dict(BASE,days=[3]))])["answer"]
    assert "Wednesday" in ask("What is Aru's timetable?")["answer"]
    assert "If Monday" in ask("Does Class 4 at MAMS has school tomorrow?",[])["answer"]
    assert "8:15 am" not in ask("Does Class 9 at MAMS have school tomorrow?")["answer"]



def test_weekday_and_calendar_conflict():
    assert not school_plans(doc("Class IV holiday Sunday 21 December 2026","Calendar"))
    assert not school_plans(doc("Class IV holiday for selected groups on 21 December 2026","Calendar"))
    t=dict(BASE,entries=[["closed",MON,MON],["exam",MON,MON]])
    assert "also lists an exam" in plan(D,{},t)["text"]
    assert "separate exam notice" in plan(D,dict(events=[event("exam")]),BASE)["text"]
    assert plan(D,dict(events=[event("closed"),event("physical")]),BASE)["kind"]=="hold"
