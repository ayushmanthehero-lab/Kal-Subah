"""Synthetic scope, supersession and publication regressions. No AWS requests."""
from datetime import date
from types import SimpleNamespace
import hashlib
import json
import pytest
from kal_subah import class_review as review
from kal_subah import bedrock_ai
from kal_subah.preview_feed import PreviewFeed,SCHOOL
from kal_subah.service import Service,utcnow
from kal_subah.repository import SQLiteStore
from kal_subah.settings import Settings

TODAY=date(2026,12,19)
HYBRID=("Subject: Conduct of Classes in Hybrid Mode from PS to Class V Dear Parents As per the latest "
        "directions issued by the Directorate of Education, Delhi (vide Circular No. DE.23(28)/Sch.Br./2026/488 "
        "dated 06.11.2026), in view of the prevailing air quality, classes from PS to Class V will continue to be "
        "conducted in Hybrid Mode (both physical and online) from November 17, 2026, until further orders. "
        "We appreciate your support in ensuring regular attendance and following school guidelines so that classes run smoothly. Regards HOS")
RESUME=("Dear Parents According to DE.23(28)/Sch.Br./2026/505 all classes in the school shall be held in normal "
        "(physical) mode for all students from tomorrow. [Page 2] DIRECTORATE OF EDUCATION DE.23(28)/Sch.Br./2026/505 "
        "classes for all the students shall be conducted in normal (in physical mode)")
PTM=("Subject: PTM for Classes IV to IX & XI Dear Parents The parent-teacher meeting will be held on Saturday, "
     "November 21, 2026 for classes VI to IX & XI as per the following schedule:")
CLOSE="Dear Parents, On November 21, 2026, regular classes for grades IV to V will be suspended. Exams will be held as scheduled. Regards HOS"


@pytest.fixture
def service(tmp_path,monkeypatch):
    s=Service(SQLiteStore(tmp_path/"review.db"),Settings(data_dir=tmp_path,aws=False,vercel=False,
              bedrock_model_id="global.amazon.ergo-1.0",auto_draft=False))
    s.seed()
    s.preview_feed=PreviewFeed(s)
    monkeypatch.setattr(bedrock_ai,"_ist_today",lambda:TODAY)
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",lambda *a,**k:pytest.fail("Unexpected call"))
    yield s
    s.store.db.close()


def put(s,n,body,issued=18,**extra):
    url=f"https://agrasenschool.com/admin/uploads/circulars/{n}.pdf"
    entry=SimpleNamespace(url=url,position=n,title=f"Circular {n}",published=date(2026,11,issued))
    text=f"[Page 1] MAHARAJA AGRASEN MODEL SCHOOL CD-BLOCK, PITAMPURA, DELHI Circular No. MAMS/2026-27/{n} November {issued}, 2026 "+body
    doc=dict(id=f"doc-{n}",source_id=SCHOOL,origin="official_website",text=text,text_provenance="embedded_document_text",
             status="pending",url=url,sha256=hashlib.sha256(text.encode()).hexdigest(),content_type="application/pdf",
             observed_at=utcnow(),page_count=1+int("[Page 2]" in body))
    doc.update(extra)
    s.store.put("DOCUMENT",doc["id"],doc,0)
    return doc,entry


def run(s,*pairs):
    f=s.preview_feed
    f.listing(SCHOOL,[e for d,e in pairs])
    for d,e in pairs:
        f.received(SCHOOL,e.url,d)
    f.rows,stats=review.review(f,TODAY)
    return stats


def ask(s,q):
    return bedrock_ai.answer_parent_question(s,dict(question=q,profiles=[
        dict(alias=n,grade=g,school_id="mams-delhi") for n,g in [("Aru",4),("Ani",9)]]))


def test_supersession_per_child(service):
    run(service,put(service,51,HYBRID,16),put(service,52,RESUME))
    r=ask(service,"Did both children have school on 2026-11-17?")
    assert "Aru (Class 4): Hybrid" in r["answer"] and "Ani (Class 9): No matching" in r["answer"]
    assert len(r["proof"])==2 and "Superseded" in r["answer"]
    r=ask(service,"Did both children have school on 19 November 2026?")
    assert r["answer"].count("Return to in-person")==2 and "Hybrid" not in r["answer"]
    assert not review.select(service.preview_feed.current(),4,"2026-12-20","regular")


def test_meeting_conflict(service):
    stats=run(service,put(service,54,PTM))
    assert stats["ambiguous"]==1 and not service.store.list("NOTICE")
    r=ask(service,"Was there a PTM on 2026-11-21?")
    assert r["topic"]=="meeting" and "IV to IX" in r["answer"] and "VI to IX" in r["answer"]
    assert not r["decisions"] and r["warning"]


def test_exam_exception_and_repeat(service):
    pair=put(service,56,CLOSE)
    for _ in range(2):
        run(service,pair)
    n,=service.store.list("NOTICE")
    assert {r["field"] for r in n["rules"]}=={"exam","attendance"}
    assert n["rules"][0]["grades"]==[4,5]
    assert n["rules"][1]["activities"]==["exam"]
    r=ask(service,"Did exams still happen if classes were suspended on 2026-11-21?")
    assert "Exams as scheduled" in r["answer"] and "Regular classes suspended" in r["answer"]
    assert service.decide(dict(school_id="mams-delhi",date="2026-11-21",grade=4,activity="regular"))["status"]!="confirmed"


def test_conflicts_not_published(service):
    run(service,put(service,55,CLOSE),put(service,56,CLOSE.replace("suspended","held online")))
    assert not service.store.list("NOTICE")
    assert "disagree" in ask(service,"Did both children have school on 2026-11-21?")["answer"]


@pytest.mark.parametrize("change",[dict(origin="staff_upload"),dict(text_provenance="windows_ocr_requires_review"),
    dict(replaced_by="new"),dict(transcription_actor="staff"),dict(status="rejected"),dict(page_count=2)])
def test_fail_closed(service,change):
    run(service,put(service,55,CLOSE,**change))
    assert not service.store.list("NOTICE") and not service.preview_feed.current()


def test_mismatch_and_unmodelled_exception(service):
    d,e=put(service,51,CLOSE)
    e.title="Circular 52"
    run(service,(d,e),put(service,53,CLOSE+" Except Class IV."))
    assert not service.store.list("NOTICE")


def test_time_conversion(service):
    run(service,put(service,57,"Dear Parents, On November 21, 2026, classes for grades IV and IX will start at 9:45 am. Regards HOS"))
    assert service.store.list("NOTICE")[0]["rules"][0]["value"]=="09:45"


@pytest.mark.parametrize("mode",["ok","bad_grade","bad_quote","unavailable"])
def test_independent_model_check(service,monkeypatch,mode):
    service.preview_feed=PreviewFeed(service,use_ergo=True)
    d,e=put(service,57,CLOSE)
    calls=[]
    def model(prompt,body,*a,**kw):
        assert "Aru" not in body and "Ani" not in body and kw["single_attempt"]
        calls.append(1)
        if mode=="unavailable":
            raise TimeoutError()
        return json.dumps(dict(events=[dict(kind=k,grades=[4,9] if mode=="bad_grade" else [4,5],
                     day="2026-11-21",at=None,quote="unsupported quote!" if mode=="bad_quote" else CLOSE)
                     for k in ("closed","exam")])),{}
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",model)
    run(service,(d,e))
    run(service,(d,e))
    assert len(calls)==1 and bool(service.store.list("NOTICE"))==(mode=="ok")


def test_replacement_stops_old_statement(service):
    d,e=put(service,55,CLOSE)
    run(service,(d,e))
    assert service.preview_feed.current()
    old=service.store.get("DOCUMENT",d["id"])
    old["replaced_by"]="new"
    service.store.put("DOCUMENT",old["id"],old,old["version"])
    assert not service.preview_feed.current()


def test_bounded_ai_disagreement_never_auto_publishes(service,monkeypatch):
    service.preview_feed=PreviewFeed(service,use_ergo=True)
    pairs=[put(service,i,CLOSE) for i in range(20,32)]
    calls=[]
    def mock(*args,**kwargs):
        calls.append(1)
        return '{"events":[]}',{}
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",mock)
    run(service,*pairs)
    run(service,*pairs)
    assert len(calls)==8 and not service.store.list("NOTICE")
    assert not service.preview_feed.current()


def test_delhi_announcement_needs_two_dates_and_school_scope():
    text=("[Page 1] DIRECTORATE OF EDUCATION Dated: 13/12/2026 all Offices & Schools under the Directorate of Education "
          "(including Unaided Recognised Pvt. Schools) shall observe Holiday on Monday the 14th December, 2026. "
          "[Page 2] Dated: 13.12.2026 Monday, the 14th December, 2026, as a Public Holiday in Educational Institutions")
    d=dict(url="https://www.edudel.nic.in/test.pdf",source_id="delhi-doe",origin="official_website",status="pending",
           text_provenance="embedded_document_text",content_type="application/pdf",id="doe",sha256="abc",text=text)
    entry=SimpleNamespace(published=date(2026,12,13))
    assert review.authority_holiday(d,entry)["day"]=="2026-12-14"
    for wrong in ("15th","24th"):
        assert not review.authority_holiday(dict(d,text=text.replace("14th",wrong,1)),entry)
    assert not review.authority_holiday(dict(d,text=text.replace("Pvt. Schools","Schools")),entry)


def test_duplicate_same_day_and_ref_blocked(service):
    d,e=put(service,51,HYBRID,16)
    f=service.preview_feed
    f.listing(SCHOOL,[e,SimpleNamespace(url="https://agrasenschool.com/duplicate.pdf",title=e.title,published=e.published,position=2)])
    f.received(SCHOOL,e.url,d)
    rows,stats=review.review(f,TODAY)
    assert not rows and stats["held"]==1


def test_unread_attachment_cannot_end_hybrid(service):
    run(service,put(service,51,HYBRID,16),put(service,52,RESUME.replace("conducted in normal","cancelled")))
    r=ask(service,"Did both children have school on 2026-11-17?")
    assert "Superseded" not in r["answer"]
    assert not review.select(service.preview_feed.current(),4,"2026-11-19","regular")
