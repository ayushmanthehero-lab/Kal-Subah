"""Local collection and evidence review for the isolated parent pilot."""
from collections import Counter
from datetime import datetime, timedelta
import re
import threading

from .automatic import IST
from .fixtures import get_sources
from .service import Service
from .local_ocr import recover, PROVENANCE

SCHOOL = "mams-circulars"
DOE = "delhi-doe"
ROW = re.compile(r"circular\s*(?:no\.?\s*)?(\d{1,5})", re.I)
HEADER = re.compile(
    r"^\[Page 1\] MAHARAJA AGRASEN MODEL SCHOOL (?:\[Sr\. Secondary\] )?"
    r"CD[- ]BLOCK, PITAMPURA, DELHI(?:\s*-\s*110034)? "
    r"Circular No\.?\s*:?\s*MAMS/(\d{4})-(\d{2})/(\d{1,5}) "
    r"([A-Za-z]+ \d{1,2}, \d{4})\b", re.I)
PDF = re.compile(r"https://(?:www\.)?agrasenschool\.com/(?:admin/)?uploads?/circulars/[\w-]+\.pdf",re.I)


def matched_header(doc, entry, today):
    """Check bibliographic details only. Do not copy arbitrary PDF text into parent UI."""
    if (not doc or doc.get("origin")!="official_website" or doc.get("source_id")!=SCHOOL
            or doc.get("replaced_by") or doc.get("status") not in {"approved","pending"}
            or doc.get("transcription_actor") or doc.get("text_provenance")!="embedded_document_text"
            or doc.get("content_type")!="application/pdf" or doc.get("url")!=entry.url
            or not PDF.fullmatch(entry.url) or not today-timedelta(days=29)<=entry.published<=today):
        return
    row=ROW.fullmatch(entry.title.strip())
    text=" ".join((doc.get("text") or "")[:900].split())
    header=HEADER.match(text)
    if not row or not header or int(header[3])!=int(row[1]):
        return
    try:
        issued=datetime.strptime(header[4],"%B %d, %Y").date()
    except ValueError:
        return
    year=issued.year-int(issued.month<4)
    if issued!=entry.published or year!=int(header[1]) or (year+1)%100!=int(header[2]):
        return
    item=dict(number=int(header[3]),published=str(issued),url=entry.url)
    # Label a PTM only when the subject and body independently name the same class.
    meeting=re.match(r" Subject: PTM for Grade ([IVX]+) Dear Parents The parent-teacher meeting "
                     r"will be held on [A-Za-z]+, [A-Za-z]+ \d{1,2}, \d{4} for Grade \1 as per\b",
                     text[header.end():],re.I)
    numerals="I II III IV V VI VII VIII IX X XI XII".split()
    if meeting and meeting[1].upper() in numerals:
        grade=numerals.index(meeting[1].upper())+1
        item.update(subject=f"Parent-teacher meeting for Class {grade}",grade=grade)
    return item


def progress(state):
    return dict(state=state,checked=0,total=None,unreadable=0,ocr=0,failed=0,items=[],issues=[],reading=False)


class PreviewFeed:
    def __init__(self, service,use_ergo=False):
        cfg=service.config
        if (cfg.aws or cfg.auth_mode!="local" or cfg.store_backend!="sqlite" or cfg.auto_draft
                or cfg.job_queue_url or cfg.email_from):
            raise RuntimeError("Public preview needs isolated local storage with no jobs or mail")
        self.worker=Service(service.store,cfg)
        self.worker.scan_observer=self
        self.stop=threading.Event()
        self.mams_enabled=threading.Event()
        self.mams_enabled.set()
        self.lock=threading.Lock()
        self.results={key:progress("waiting") for key in (SCHOOL,DOE)}
        self.registry={s["id"]:s for s in get_sources()}
        self.entries={}
        self.labels={}
        self.authority=[]
        self.use_ergo=use_ergo
        self.limit=self.remaining=8 if use_ergo else 0
        self.cache={}
        self.rows=[]
        self.listed={}
        self.collected={}

    def snapshot(self):
        with self.lock:
            return {key:dict(value) for key,value in self.results.items()}

    def listing(self,key,entries):
        if key==DOE:
            self.doe_entries={e.url:e for e in entries}
        if key==SCHOOL:
            self.listed={e.url:e for e in entries}
            self.labels={e.url:(f"Circular {int(m[1])}" if (m:=ROW.fullmatch(e.title.strip())) else f"Listing row {e.position}") +
                         f" ({e.published})" for e in entries}
            counts=Counter((e.published,int(m[1])) for e in entries if (m:=ROW.fullmatch(e.title.strip())))
            self.entries={e.url:e for e in entries if (m:=ROW.fullmatch(e.title.strip()))
                          and counts[e.published,int(m[1])]==1}
        with self.lock:
            self.results[key]["total"]=len(entries)

    def issue(self,key,url,reason,position):
        label=self.labels.get(url) if key==SCHOOL else None
        item=dict(label=label or f"Listing row {position}",reason=reason)
        if key==SCHOOL and PDF.fullmatch(url):
            item["url"]=url
        with self.lock:
            row=self.results[key]
            row["issues"]=(row["issues"]+[item])[:40]

    def failed(self,key,url,error,position):
        code=re.search(r"HTTP ([45][0-9]{2})",error)
        reason=code.group() if code else "Could not retrieve or parse file"
        self.issue(key,url,reason,position)
        with self.lock:
            self.results[key]["failed"]+=1

    def received(self,key,url,doc,position=0):
        if not doc:
            return
        if not doc.get("text") and doc.get("status")=="needs_ocr":
            with self.lock:
                self.results[key]["reading"]=True
            try:
                doc,error=recover(self.worker,doc)
            except Exception as exc:
                print("Local OCR skipped",type(exc).__name__,flush=True)
                error="Local OCR could not read this file"
            finally:
                with self.lock:
                    self.results[key]["reading"]=False
            if error:
                self.issue(key,url,error,position)
        if key==DOE:
            from .class_review import authority_holiday
            event=authority_holiday(doc,self.doe_entries.get(url))
            if event and not any(e["day"]==event["day"] for e in self.doe_next):
                self.doe_next.append(event)
        if key==SCHOOL and url in self.listed:
            self.collected[url]=doc["id"]
        match=None
        if key==SCHOOL and url in self.entries:
            match=matched_header(doc,self.entries[url],datetime.now(IST).date())
        with self.lock:
            row=self.results[key]
            row["checked"]+=1
            row["ocr"]+=int(doc.get("text_provenance")==PROVENANCE and bool(doc.get("text")))
            row["unreadable"]+=int(not doc.get("text"))
            if match:
                row["items"]=sorted(row["items"]+[match],key=lambda m:(m["published"],m["number"]),reverse=True)[:8]

    def current(self):
        with self.lock:
            rows=self.rows+self.authority
        if not rows:
            return []
        store=self.worker.store
        valid=[]
        for f in rows:
            doc=store.get("DOCUMENT",f["doc_id"])
            if (not doc or doc.get("replaced_by") or doc["status"] not in ("pending","approved")
                    or doc.get("sha256")!=f["sha"] or doc.get("transcription_actor") or
                    doc.get("url")!=f["url"] or f["quote"] not in " ".join(doc.get("text","").split())):
                continue
            if doc["status"]=="approved" and (doc.get("reviewed_by")!="machine:class-review-v1"
                    or store.get("INTERPRETATION_RETRACTION",doc["candidate"]["id"])):
                continue
            valid.append(f)
        from .class_review import combine
        return combine([dict((k,v) for k,v in f.items() if k not in ("last","ended_by")) for f in valid])

    def finish_review(self):
        from .class_review import review
        with self.lock:
            self.results[SCHOOL]["reviewing"]=True
        try:
            reviewed=review(self,datetime.now(IST).date())
            if reviewed:
                rows,stats=reviewed
                with self.lock:
                    self.rows=rows
                    self.results[SCHOOL].update(review=stats,alerts=[
                        dict(text=f["issue"],url=f["url"],number=f["number"],day=f["day"])
                        for f in rows if f.get("issue")][:10])
        except Exception as exc:
            print("Review unavailable",type(exc).__name__,flush=True)
            with self.lock:
                self.results[SCHOOL]["review_error"]=True
        finally:
            with self.lock:
                self.results[SCHOOL]["reviewing"]=False

    def scan(self,key):
        with self.lock:
            self.results[key]=progress("checking")
            if key==DOE:
                self.authority=[]
                self.doe_entries={}
                self.doe_next=[]
            if key==SCHOOL:
                self.rows=[]
                self.listed={}
                self.collected={}
        state="failed"
        try:
            source=self.worker.store.get("SOURCE",key)
            if not source or any(source.get(k)!=self.registry[key].get(k)
                                 for k in ("url","connector_type","kind","school_id","allowed_hosts")):
                raise ValueError("Unrecognized source configuration")
            self.worker.check_source(key)
            state="finished"
        except Exception as exc:
            print("Public scan incomplete",key,type(exc).__name__,flush=True)
        finally:
            if key==SCHOOL and self.listed and len(self.collected)+self.results[key]["failed"]==len(self.listed):
                self.finish_review()
            with self.lock:
                if key==DOE and state=="finished":
                    self.authority=self.doe_next
                row=self.results[key]
                if (row["checked"] and state=="failed") or row["unreadable"]:
                    state="partial"
                row.update(state=state,at=datetime.now(IST).isoformat())
                print(key,state,row["checked"],"of",row["total"],"files,",len(row["items"]),"recent matches",flush=True)

    def reserve_call(self):
        with self.lock:
            if self.remaining<=0:
                return False
            self.remaining-=1
            return True

    def run(self):
        import time
        due={SCHOOL:0,DOE:0}
        while not self.stop.is_set():
            for key in (SCHOOL,DOE):
                if self.stop.is_set():
                    return
                if key==SCHOOL and not self.mams_enabled.is_set():
                    continue
                if time.monotonic()>=due[key]:
                    self.scan(key)
                    due[key]=time.monotonic()+3600
            self.stop.wait(1)
