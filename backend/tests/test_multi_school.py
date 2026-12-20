"""Multi-campus regression tests. No remote school, AWS account or child records needed."""
from datetime import timedelta
import json
from unittest.mock import Mock
import pytest
from kal_subah import bedrock_ai, public_review, public_sites
from kal_subah.campus_network import CampusNetwork, now
from kal_subah.family_setup import family_preview
from test_preview_feed import local
from test_connectors import response, fake_fetch

RK="dps-rkp"
MR="dps-mathura-road"
HOME="https://dpsrkp.net/"
DAY="2026-05-21"
PRIMARY="We will close the school for students from Nursery to Classes VIII for summer vacation with effect from May 21, 2026."
SENIOR="Classes IX – XII will follow revised timings from 7:10 am to 11:30 am on May 21 and 22, 2026."
EXAM="Class VI exams will take place on 21 May 2026."

@pytest.fixture
def net(local,monkeypatch):
    monkeypatch.setenv("PARENT_LOCAL_FAMILY","1")
    local.network=network=CampusNetwork(local,local.preview_feed)
    network.active.update(network.sites)
    network.fetch=fake_fetch({
        HOME:'<a href="academic">Academic Calendar</a><a href="/login/notices">Notices</a><a href="https://wa.me/x">Updates</a>',
        HOME+"academic":'<table><tr><td>May exam date sheet</td><td><a href="term.pdf">Download</a></td></tr></table>',
        HOME+"category/notices/":'<h2>Notices</h2><a href="/summer">Revised school timings</a>',
        HOME+"summer":'<article><p>'+PRIMARY+'</p><p>'+SENIOR+'</p></article>',
        HOME+"category/cbse-circulars/":'<a href="https://outside.invalid/x.pdf">Exam</a>',
        HOME+"calendar/":'<h1>School calendar</h1>',
        HOME+"term.pdf":response(HOME+"term.pdf",b"original","application/pdf")
    })
    monkeypatch.setattr(public_sites,"extract_text",lambda r,settings:(EXAM,1))
    return network


def test_family(net):
    def parse(message):
        return family_preview(net.service,message)["children"]
    assert parse("My daughter studies in Class 6 at Delhi Public School, RK Puram.")==[dict(alias="",grade=6,school_id=RK)]
    for school in ("DPS","Delhi Public School","Modern School","DPS Vasant Kunj"):
        assert parse("Son in class 6 at "+school)[0]["school_id"] is None
    rows=parse("Anu in Class 4 at DPS R.K. Puram and Sam in Class 6 at DPS Mathura Road.")
    assert [p['school_id'] for p in rows]==[RK,MR]
    assert parse("Raj in class 3 at Modern School, Barakhamba Road")[0]['school_id']=="modern-barakhamba"
    with pytest.raises(ValueError,match="campus"):
        bedrock_ai.answer_parent_question(net.service,dict(question="What is the schedule for DPS?",profiles=rows))


def test_crawl_and_answer(net):
    net.scan(RK)
    urls=[c.args[0] for c in net.fetch.call_args_list]
    assert len(set(urls))==len(urls)==7
    assert all(u.startswith(HOME) and "login" not in u for u in urls)
    assert net.snapshot(RK,6)["status"]=="partial"
    assert {e["kind"] for e in net.snapshot(RK,6)["events"]}=={"closed","exam"}
    assert {e["day"] for e in net.snapshot(RK,9)["events"] if e["kind"]=="timing"}=={DAY,"2026-05-22"}
    assert not net.snapshot(MR,6)["events"]
    profiles=[dict(alias="Anu",grade=6,school_id=RK),dict(alias="Sam",grade=6,school_id=MR)]
    def ask(q):
        return bedrock_ai.answer_parent_question(net.service,dict(question=q,profiles=profiles,date=DAY))
    result=ask("Do they have school on 2026-05-21?")
    assert result["engine"]=="public_schools" and PRIMARY in result["answer"] and SENIOR not in result["answer"]
    assert PRIMARY not in result["answer"].split("Sam")[-1]
    assert ask("Is there an exam at DPS RK Puram on 2026-05-21?")["proof"][0]["text"]==EXAM
    assert "Sam" not in ask("Show me circulars from DPS RK Puram")["answer"]
    net.data[RK]["at"]=(now()-timedelta(hours=3)).isoformat()
    assert not net.snapshot(RK,6)["events"]


def test_new_and_replaced_sources(net):
    net.fetch=lambda url,*_:response(url,"<p>"+PRIMARY+"</p>")
    net.scan(RK)
    before=net.snapshot(RK,6)["events"][0]["id"]
    net.scan(RK)
    assert net.snapshot(RK,6)["events"][0]["id"]==before
    net.fetch=lambda url,*_:response(url,"<p>"+EXAM+"</p>")
    net.scan(RK)
    assert [e["kind"] for e in net.snapshot(RK,6)["events"]]==["exam"]
    net.fetch=fake_fetch({})
    net.scan(RK)
    assert not net.snapshot(RK,6)["events"]


def test_ergo_binding_and_budget(net,monkeypatch):
    line="Grade VI will visit the library on 21 May 2026."
    event=dict(kind="notice",quote=line,grades=[6],days=[DAY])
    items=[dict(event,grades=[4]),dict(event,quote="Changed."),dict(event,days=["2026-05-22"]),event]
    model=Mock(return_value=(json.dumps({"events":items}),{}))
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",model)
    net.feed.use_ergo=True
    net.feed.remaining=1
    net.fetch=lambda url,*_:response(url,"<p>"+line+"</p>")
    net.scan(RK)
    net.scan(RK)
    assert model.call_count==1 and net.feed.remaining==0
    assert "Ergo" in net.snapshot(RK,6)["events"][0]["method"]
    assert not net.snapshot(RK,4)["events"]
    assert len(net.snapshot(RK,6)["events"])==1
    assert not net.feed.reserve_call()


def test_conflict_and_exceptions():
    def extract(text):
        return public_review.direct(dict(text=text,url=HOME,ocr=False))
    opposite=extract("Class VI will have physical classes on 21 May 2026.")
    matches=public_review.verified(extract(PRIMARY)+opposite+extract(EXAM))
    assert [m["grade"] for m in matches if m["conflict"]]==[6,6]
    assert not extract(PRIMARY+" Except for the participants.")
    assert not extract("Class 6 will not have online classes on May 21, 2026.")
    assert not extract("Class 6 will have online classes on February 30, 2026.")
    assert not extract("Class 6 will have online classes.")
    assert not extract("Class 6 will attend online classes on 1 January 2026 and 2 January 2026.")


def test_ocr_and_private_pages(net,monkeypatch):
    def visit(url,*_):
        if url.endswith(".jpg"):
            return response(url,b"fixture","image/jpeg")
        return response(url,'<img alt="Exam notice" src="/scan.jpg"><a href="password">Exam schedule</a>')
    monkeypatch.setattr(public_sites,"recognize",lambda *_:([EXAM],None))
    net.fetch=visit
    net.scan(RK)
    info=net.snapshot(RK,6)
    assert info["ocr"]==1 and not info["events"]
    assert all("password" not in s["url"] for s in info["sources"])
    with pytest.raises(ValueError):
        public_sites.parse_page(b'<form><input type="password"></form>')


def test_config_only_site(net,tmp_path):
    path=tmp_path/"sites.json"
    path.write_text(json.dumps([dict(id="test-campus",name="Test, Branch",home="https://school.invalid/",
                                      state="Demo",district="Demo",aliases=["Demo school"])]))
    added=public_sites.directory(path)
    assert added["test-campus"]["source"]["allowed_hosts"]==["school.invalid","www.school.invalid"]
    def fetch(url,*_):
        return response(url,'<a href="/term">Exam schedule</a>' if url.endswith("/") else "<div>"+EXAM+"</div>")
    school=CampusNetwork(net.service,net.feed,added,fetch)
    school.scan("test-campus")
    assert school.snapshot("test-campus",6)["events"][0]["kind"]=="exam"

def test_seasonal_table_and_different_branch(net):
    def fetch(url,*_):
        if url.endswith("timings.php"):
            return response(url,"""<h4>Classes II To XII</h4><table>
              <tr><th>Details</th><th>WINTER</th><th>SUMMER</th></tr>
              <tr><td>Bus departures</td><td>2:30 pm</td><td>1:30 pm</td></tr>
              <tr><td>School Timings</td><td>8:15 a.m. - 2:15 p.m.</td><td>7:20 a.m. – 1:10 p.m.</td></tr>
              </table>""")
        return response(url,"<p>Welcome</p>")
    net.fetch=fetch
    net.scan(MR)
    assert not net.snapshot(MR,1)["hours"]
    assert not net.snapshot(RK,6)["hours"]
    d=bedrock_ai.answer_parent_question(net.service,dict(question="What are their normal school timings?",
            profiles=[dict(school_id=MR,grade=6,alias="A")]))
    assert "WINTER 8:15" in d["answer"] and "SUMMER 7:20" in d["answer"]
    assert "departures" not in d["answer"] and not net.snapshot(MR,6)["events"]


def test_weekday_and_specific_exception():
    def read(text):
        return public_review.direct(dict(text=text,url=HOME,ocr=False))
    assert read("Class VI exams will proceed as scheduled despite regular classes being suspended on 21 May 2026.")[0]["kind"]=="exam"
    assert not read("Class VI exams will take place on Monday 21 May 2026.")
    assert not read("Class VI exams for selected groups will take place on 21 May 2026.")
    assert not read("Notice dated 21 May 2026 for Class VI examinations.")
    assert public_review.scope("Class 6, 1 May 2026")==[6]
    assert not read("Class VI-A exams will take place on 21 May 2026.")


def test_grade_exception_and_separate_correction(net):
    text="All classes will be suspended on 21 May 2026 except Classes IX and X."
    events=public_review.direct(dict(text=text,url=HOME,ocr=False))
    assert events and 9 not in events[0]["grades"] and 10 not in events[0]["grades"]
    assert 6 in events[0]["grades"]
    def fetch(url,*_):
        if url.endswith("/calendar/"):
            return response(url,"<p>Correction for Class VI on 21 May 2026. Further details pending.</p>")
        return response(url,"<p>"+text+"</p>")
    net.fetch=fetch
    net.scan(RK)
    assert net.snapshot(RK,6)["events"][0]["conflict"]
    assert net.snapshot(RK,6)["events"][0]["correction"]==HOME+"calendar/"
    assert not net.snapshot(RK,7)["events"][0]["conflict"]
    assert not net.snapshot(RK,9)["events"]


def test_dns_error_uses_only_unchecked_links(net):
    def failed(*_):
        raise public_sites.FetchError("Source hostname could not be resolved")
    net.fetch=failed
    net.scan(RK)
    info=net.snapshot(RK,6)
    assert "DNS" in info["issues"][0] and not info["events"] and not info["sources"]
    assert info["manual"][0]["url"]==HOME+"category/notices/"
    result=bedrock_ai.answer_parent_question(net.service,dict(question="Show me the official sources.",
        profiles=[dict(alias="Sam",grade=6,school_id=RK)]))
    assert not result["proof"] and any("unchecked" in r["name"] for r in result["references"])


def test_junior_branch_must_be_selected(net):
    net.active.clear()
    net.watch(RK,4)
    assert not net.active
    info=net.snapshot(RK,4)
    assert info["status"]=="choose" and not info["events"]
    assert [c["id"] for c in info["choices"]]==["dps-eok","dps-vv"]
    assert net.options("dps-eok",6)[0]["id"]==RK
    assert not net.options("dps-vv",4) and not net.options(RK,6)
    rows=family_preview(net.service,"Anu in Class 4 at DPS East of Kailash and Sam in Class 6 at DPS Mathura Road.")["children"]
    assert [r["school_id"] for r in rows]==["dps-eok",MR]
    answer=bedrock_ai.answer_parent_question(net.service,dict(question="Does Anu have school tomorrow?",
            profiles=[dict(alias="Anu",grade=4,school_id=RK)]))
    assert "Choose the campus" in answer["answer"] and not answer["proof"] and not net.active


def test_public_progress_is_current_and_has_no_unfinished_claims(net):
    snapshots=[]
    def fetch(url,*_):
        snapshots.append(net.snapshot(MR,6))
        return response(url,"<p>"+EXAM+"</p>")
    net.fetch=fetch
    net.scan(MR)
    assert snapshots[0]["status"]=="checking" and "file 1" in snapshots[0]["progress"]
    assert snapshots[-1]["sources"] and not snapshots[-1]["events"]
    assert net.snapshot(MR,6)["progress"] is None
    assert not net.feed.use_ergo and net.feed.limit==0
