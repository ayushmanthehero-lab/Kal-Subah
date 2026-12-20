from datetime import datetime, timedelta
import pytest
from kal_subah import service, bedrock_ai
from kal_subah.automatic import IST
from kal_subah.acquisition import FetchError
from kal_subah.preview_feed import PreviewFeed, SCHOOL
from kal_subah.settings import Settings
from kal_subah.repository import SQLiteStore
from test_connectors import MAMS, row, school_page, response, fake_fetch

URL="https://agrasenschool.com/admin/uploads/circulars/notice-1.pdf"


@pytest.fixture
def local(tmp_path,monkeypatch):
    monkeypatch.setenv("AUTO_MAMS_LEAVE","false")
    s=service.Service(SQLiteStore(tmp_path/"test.db"),Settings(data_dir=tmp_path,
                      aws=False,vercel=False,auto_draft=False,bedrock_model_id="global.amazon.ergo-1.0"))
    s.seed()
    s.preview_feed=PreviewFeed(s)
    yield s
    s.store.db.close()


def simulate(monkeypatch,s,number=60,extra="missing",age=1,bad_date=False):
    day=datetime.now(IST).date()-timedelta(days=age)
    year=day.year-int(day.month<4)
    title=f"Circular No. MAMS/{year}-{(year+1)%100:02d}/{number} {day:%B %d, %Y}"
    text="[Page 1] MAHARAJA AGRASEN MODEL SCHOOL CD-BLOCK, PITAMPURA, DELHI "+title+" Subject: PTM for Grade XII Dear Parents The parent-teacher meeting will be held on Wednesday, December 16, 2026 for Grade XII as per the following schedule"
    published=(day+timedelta(days=int(bad_date))).strftime("%d-%m-%Y")
    other=URL.replace("-1.pdf","-2.pdf")
    listing=school_page([row(1,published,"Circular 60"),row(2,published,"Circular 60" if extra=="duplicate" else "Circular 59")],total=2)
    fetch=fake_fetch({MAMS:listing,URL:response(URL,b"original","application/pdf"),
                      other:FetchError("Source returned HTTP 404") if extra=="missing" else response(other,b"no OCR","application/pdf")})
    monkeypatch.setattr(service,"download",fetch)
    monkeypatch.setattr(service,"extract_text",lambda r,limits:(text if r.url==URL else "",1))
    monkeypatch.setattr("kal_subah.collection.time.sleep",lambda t:None)
    s.preview_feed.scan(SCHOOL)
    return s.preview_feed.snapshot()[SCHOOL]


def test_partial_safe_directory(local,monkeypatch):
    row=simulate(monkeypatch,local)
    assert row["state"]=="partial" and row["checked"]==1 and row["total"]==2
    assert row["items"][0]["number"]==60 and row["items"][0]["url"]==URL
    assert local.store.get("SOURCE",SCHOOL)["status"]=="error"
    assert not local.store.list("NOTICE") and not local.store.list("JOB")
    monkeypatch.setattr(bedrock_ai,"converse_bedrock",lambda *a,**k:pytest.fail("Unexpected billable request"))
    r=bedrock_ai.answer_parent_question(local,dict(question="What are the latest circulars from my children's school?",
        profiles=[dict(alias=n,school_id="mams-delhi",grade=g) for n,g in [("Aru",4),("Ani",9)]]))
    assert r["engine"]=="public_index" and r["directory"]==row and not r["related"]
    assert "Aru" in r["answer"] and "Ani" in r["answer"] and "attendance" not in r["answer"].lower()
    assert "Class 12" in r["answer"] and "different class" in r["answer"]
    simulate(monkeypatch,local)
    assert len(local.store.list("DOCUMENT"))==1
    monkeypatch.setattr(service,"download",fake_fetch({MAMS:FetchError("offline")}))
    local.preview_feed.scan(SCHOOL)
    assert local.preview_feed.snapshot()[SCHOOL]["state"]=="failed"
    assert local.preview_feed.snapshot()[SCHOOL]["items"]==[]


@pytest.mark.parametrize("change",[dict(number=61),dict(age=30),dict(age=-1),dict(extra="duplicate"),dict(bad_date=True)])
def test_uncertain_files_excluded(monkeypatch,local,change):
    result=simulate(monkeypatch,local,**change)
    assert not result["items"] and result["state"]=="partial"
    assert not local.store.list("NOTICE")


def test_no_billing(local):
    local.config.auto_draft=True
    with pytest.raises(RuntimeError):
        PreviewFeed(local)

def test_ocr_text_is_unreviewed_and_reused(monkeypatch,local):
    from kal_subah import local_ocr
    calls=[]
    def recognize(path,timeout):
        calls.append(path)
        return ["School class notice. Please check the original before use."],None
    monkeypatch.setattr(local_ocr,"recognize",recognize)
    result=simulate(monkeypatch,local,extra="image")
    assert result["ocr"]==1 and result["unreadable"]==0 and result["checked"]==2
    d=next(d for d in local.store.list("DOCUMENT") if d.get("text_provenance")==local_ocr.PROVENANCE)
    assert d["status"]=="pending" and d["candidate"] is None
    assert not local.store.list("NOTICE") and not local.store.list("JOB")
    assert simulate(monkeypatch,local,extra="image")["ocr"]==1 and len(calls)==1


def test_missing_links_are_distinct_from_unreadable(monkeypatch,local):
    result=simulate(monkeypatch,local)
    assert result["failed"]==1 and not result["unreadable"]
    assert result["issues"][0]["reason"]=="HTTP 404"
    assert "Circular 59" in result["issues"][0]["label"]


@pytest.mark.parametrize("pages",[[],["tiny"],["Long enough to pass recognition in page one alone.",""]])
def test_ocr_incomplete_fails_closed(monkeypatch,local,pages):
    from kal_subah import local_ocr
    monkeypatch.setattr(local_ocr,"recognize",lambda path,timeout:(pages,None))
    result=simulate(monkeypatch,local,extra="image")
    assert result["state"]=="partial" and not result["ocr"] and result["unreadable"]==1
    assert not local.store.list("NOTICE")


def test_changed_pdf_not_read(monkeypatch,local):
    from kal_subah import local_ocr
    monkeypatch.setattr(local_ocr,"recognize",lambda path,timeout:(None,"Offline"))
    simulate(monkeypatch,local,extra="image")
    doc=next(x for x in local.store.list("DOCUMENT") if x["status"]=="needs_ocr")
    path=local.config.data_dir/doc["evidence_key"]
    path.write_bytes(b"changed")
    monkeypatch.setattr(local_ocr,"recognize",lambda *a:pytest.fail("Must not OCR changed file"))
    assert local_ocr.recover(local,doc)[1]=="Original unavailable or changed"
    path.unlink()
    monkeypatch.setattr(local_ocr,"recognize",lambda *a:(["Re-downloaded original PDF. Document text exceeds 30 characters."],None))
    assert simulate(monkeypatch,local,extra="image")["ocr"]==1
