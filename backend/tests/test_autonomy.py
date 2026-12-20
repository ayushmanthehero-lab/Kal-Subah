from datetime import datetime, timedelta
from kal_subah import notifications as alerts
from kal_subah.automatic import after_scan, study_leave, IST
from kal_subah.repository import SQLiteStore
from kal_subah.service import Service, utcnow
from kal_subah.settings import Settings


def setup_school(tmp_path):
    s = Service(SQLiteStore(tmp_path/"test.sqlite3"), Settings(aws=False,data_dir=tmp_path,bedrock_model_id=""))
    s.seed()
    for source in s.store.list("SOURCE"):
        stamp=utcnow()
        source.update(status="healthy", monitor_enabled=True, coverage_review_required=False,
                      pending_review=False,last_checked_at=stamp,last_success_at=stamp)
        s.store.put("SOURCE",source["id"],source,source["version"])
    return s


def test_digest_once_even_if_unchanged(tmp_path,monkeypatch):
    s=setup_school(tmp_path)
    alerts.subscribe(s,"parent","mams-delhi",4,"regular",False,None,True)
    alerts.subscribe(s,"other","mams-delhi",9,"regular",False,None)
    monkeypatch.setattr(alerts,"evening",lambda:False)
    assert alerts.process_changes(s)["created"]==0
    monkeypatch.setattr(alerts,"evening",lambda:True)
    assert alerts.process_changes(s)["created"]==1
    assert alerts.process_changes(s)["created"]==0
    assert s.store.list("NOTIFICATION#parent")[0]["daily"]
    assert not s.store.list("NOTIFICATION#other") and not s.store.list("OUTBOX")


def test_machine_review_scope(tmp_path,monkeypatch):
    s=setup_school(tmp_path)
    today=datetime.now(IST).date()
    tomorrow=today+timedelta(days=1)
    year=today.year-(today.month<4)
    url="https://agrasenschool.com/admin/uploads/circulars/test.pdf"
    text=(f"[Page 1] MAHARAJA AGRASEN MODEL SCHOOL [Sr. Secondary] CD-BLOCK, PITAMPURA, DELHI- 110034 "
          f"Circular No. MAMS/{year}-{(year+1)%100:02d}/53 {today:%B %d, %Y} Dear Parents "
          f"This is to inform you that Grades X and XII will have a study leave on {tomorrow:%B %d, %Y} "
          "in view of the upcoming pre-board I examination. Kindly ensure that your ward utilise the day well "
          "to prepare for the Examination. Thank you for your cooperation. Warm regards HOS")
    doc=dict(id="doc-test",url=url,source_id="mams-circulars",text=text,origin="official_website",
             status="pending",text_provenance="embedded_document_text",page_count=1,
             content_type="application/pdf",sha256="a"*64,observed_at=utcnow())
    for change in [dict(text=text+" Except class X."),dict(origin="staff_upload"),dict(page_count=2),
                   dict(url=url.replace("agrasenschool","other")),dict(text=text.replace("XII","XI"))]:
        assert study_leave({**doc,**change},today) is None
    assert study_leave(doc,today+timedelta(days=10)) is None
    s.store.put("DOCUMENT",doc["id"],doc,0)
    monkeypatch.delenv("AUTO_MAMS_LEAVE",raising=False)
    after_scan(s,doc["source_id"],{url})
    assert not s.store.list("NOTICE")
    monkeypatch.setenv("AUTO_MAMS_LEAVE","true")
    after_scan(s,doc["source_id"],{url})
    assert len(s.store.list("NOTICE"))==1
    for grade,activity,expected in [(10,"regular",True),(12,"regular",True),(9,"regular",False),(10,"exam",False)]:
        result=s.decide(dict(school_id="mams-delhi",grade=grade,date=str(tomorrow),activity=activity))
        assert (result["attendance"]=="closed" and result["status"]=="confirmed")==expected, result



def test_duplicate_text_skips_paid_draft_without_copying_approval(tmp_path):
    from dataclasses import replace
    s=setup_school(tmp_path)
    s.config=replace(s.config,auto_draft=True)
    for key in ("original","repeat"):
        s.store.put("DOCUMENT",key,dict(id=key,source_id="delhi-doe",status="pending",
                    origin="official_website",text="Same public circular text",url="https://www.edudel.nic.in/"+key),0)
    result=s.draft_candidate("repeat",auto_version=1)
    assert result["duplicate_text_of"]=="original" and result["status"]=="pending"
    assert len(s.store.list("DOCUMENT"))==2 and not s.store.list("NOTICE")

def test_evening_mail_once_without_aws(tmp_path,monkeypatch):
    import boto3
    from dataclasses import replace
    s=setup_school(tmp_path)
    s.config=replace(s.config,email_from="sender@example.org")
    alerts.subscribe(s,"parent","mams-delhi",9,"regular",True,"parent@example.org",True)
    monkeypatch.setattr(alerts,"evening",lambda:True)
    assert alerts.process_changes(s)["created"]==1
    assert alerts.process_changes(s)["created"]==0
    s.config=replace(s.config,aws=True)
    sent=[]
    class FakeSES:
        def send_email(self,**kw):
            sent.append(kw)
            return {"MessageId":"mock-id"}
    monkeypatch.setattr(boto3,"client",lambda *args,**kwargs:FakeSES())
    assert alerts.send_pending(s)["sent"]==1
    assert alerts.send_pending(s)["sent"]==0
    assert len(sent)==1 and "evening update" in sent[0]["Message"]["Subject"]["Data"]


def test_missing_duplicate_link_keeps_coverage_blocked(tmp_path,monkeypatch):
    from kal_subah import collection
    from kal_subah.acquisition import FetchError
    from kal_subah.connectors import ListingResult
    import pytest
    service=setup_school(tmp_path)
    bad,good,later=["https://agrasenschool.com/admin/uploads/circulars/"+x+".pdf" for x in ("missing","second","later")]
    report=ListingResult([bad,good,later],"f"*64,[],"public",3,0,None,None,3,"public_archive",
                         recent_count=3,alternate_rows={bad:[good],good:[bad]})
    monkeypatch.setattr(collection,"collect_listing",lambda *args,**kwargs:report)
    monkeypatch.setattr(collection.time,"sleep",lambda *args:None)
    seen=[]
    def ingest(source,url):
        seen.append(url)
        if url==bad:
            raise FetchError("Source returned HTTP 404")
        return {"id":"found"}
    monkeypatch.setattr(service,"ingest",ingest)
    with pytest.raises(FetchError,match="2 of 3"):
        service.check_source("mams-circulars")
    source=service.store.get("SOURCE","mams-circulars")
    assert seen==[bad,bad,good,later]
    assert source["collection_gaps"][0]["alternate_url"]==good
    assert source["status"]=="error" and source["coverage_review_required"]
    with pytest.raises(ValueError):
        service.acknowledge_coverage("mams-circulars",source["version"],"reviewed","tester")


def test_six_parent_questions(tmp_path,monkeypatch):
    from kal_subah import bedrock_ai as ai
    from datetime import date
    monkeypatch.setattr(ai,"_ist_today",lambda:date(2026,12,19))
    s=setup_school(tmp_path)
    profiles=[dict(alias="Aru",grade=4,school_id="mams-delhi"),dict(alias="Ani",grade=9,school_id="mams-delhi")]
    def ask(q):
        return ai.answer_parent_question(s,dict(question=q,profiles=profiles,date="2026-12-20"))
    for q,expected in [
        ("Do both my children have school tomorrow?","Sunday"),
        ("What are their regular school timings?","7:50 am"),
        ("Are there any upcoming winter holidays?","holiday dates"),
        ("Are there any recent school announcements?","announcements"),
        ("Are there any changes to school timings?","change to school hours"),
        ("Show me the official sources for your answers.","registered sources"),
        ("What about exams tomorrow?","Exam arrangements")]:
        assert expected in ask(q)["answer"]
    assert len(ask("Show sources")["references"])==2
    assert "Ani" not in ask("What are Aru's regular school hours?")["answer"]
