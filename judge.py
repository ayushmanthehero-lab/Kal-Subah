"""Read-only parent application. This entry point never loads the local reviewer or static AWS credentials."""
import os
import sys
import tempfile
import time
import threading
from pathlib import Path
os.environ.update(VERCEL="1",APP_ENV="demo",STORE_BACKEND="sqlite",DATA_DIR=tempfile.mkdtemp(prefix="ks-"),
    COGNITO_USER_POOL_ID="",COGNITO_CLIENT_ID="",COGNITO_DOMAIN="",AWS_BEARER_TOKEN_BEDROCK="",
    BEDROCK_MODEL_ID="",AUTO_DRAFT_NOTICES="false",EMAIL_FROM="",JOB_QUEUE_URL="",KAL_SUBAH_LOCAL_MONITOR="0",CORS_ORIGINS="")
sys.path.insert(0,str(Path(__file__).resolve().parent/"backend"))
from kal_subah.api import app
from kal_subah import aws_bridge
from kal_subah.service import get_service
from kal_subah.campus_network import CampusNetwork
from kal_subah.acquisition import download,FetchError
from fastapi.responses import JSONResponse

class PublicFeed:
    use_ergo=False
    remaining=limit=0
    stop=threading.Event()
    def current(self):
        return getattr(self,"facts",[])
    def snapshot(self):
        return {"mams-circulars":{"state":"partial"},"delhi-doe":{"state":"unavailable"}}

def school_file(url,source,config):
    if url.split("?")[0].lower().endswith((".png",".jpeg",".jpg")):
        raise FetchError("Only school HTML and text PDFs can be checked here")
    item=download(url,source,config)
    if item.content_type not in ("text/html","application/xhtml+xml","application/pdf"):
        if hasattr(item.content,"close"):
            item.content.close()
        raise FetchError("Only school HTML and text PDFs can be checked here")
    return item

class DemoNetwork(CampusNetwork):
    scan_limit=6
    def prepare(self,requests):
        if aws_bridge.configured():
            return
        from concurrent.futures import ThreadPoolExecutor
        pairs={(r["school_id"],r["grade"]) for r in requests
               if r["school_id"]=="mams-delhi" or r["school_id"] in self.sites}
        if len(pairs)>1:
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda pair:self.watch(*pair),pairs))
    def refresh_mams(self):
        from datetime import datetime, timedelta
        from collections import Counter
        from kal_subah.connectors import _mams_page
        from kal_subah.class_review import extract,combine
        from kal_subah.preview_feed import PDF
        from kal_subah.automatic import IST
        from kal_subah.acquisition import extract_text
        source=self.service.store.get("SOURCE","mams-circulars")
        today=datetime.now(IST).date()
        listing=school_file(source["url"],source,self.service.config)
        try:
            rows,_,meta=_mams_page(listing,source)
        finally:
            if hasattr(listing.content,"close"):
                listing.content.close()
        if meta[1]!=1:
            raise FetchError("Missing most recent circulars")
        counts=Counter(row.title for row in rows)
        fresh=[r for r in rows if r.published and today-timedelta(days=45)<=r.published<=today and PDF.fullmatch(r.url)]
        files=[]
        facts=[]
        for r in sorted(fresh,key=lambda x:x.published,reverse=True)[:3]:
            item=None
            if counts[r.title]!=1:
                continue
            try:
                item=school_file(r.url,source,self.service.config)
                if item.url!=r.url or item.content_type!="application/pdf":
                    continue
                text,pages=extract_text(item,self.service.config)
                doc=dict(source_id="mams-circulars",origin="official_website",status="pending",
                         text_provenance="embedded_document_text",content_type="application/pdf",url=r.url,
                         text=text,page_count=pages,id=item.sha256,sha256=item.sha256)
                events,_=extract(doc,r,True,today)
                files.append(dict(url=r.url,name=r.title+" / "+str(r.published),kind="Circulars",ocr=False))
                facts.extend(events)
            except (FetchError,ValueError,TypeError,OSError):
                continue
            finally:
                if item and hasattr(item.content,"close"):
                    item.content.close()
        return files,combine(facts),datetime.now(IST).isoformat()
    def check_mams(self):
        with self.lock:
            if time.monotonic()<getattr(self,"mams_next",0):
                return
            self.mams_next=time.monotonic()+900
            self.mams_files,self.feed.facts,self.mams_checked=[],[],None
        try:
            files,facts,stamp=self.refresh_mams()
            with self.lock:
                self.mams_files,self.feed.facts,self.mams_checked=files,facts,stamp
        except Exception:
            with self.lock:
                self.mams_next=time.monotonic()+120
    def watch(self,sid,grade=None):
        if aws_bridge.snapshot(self,sid,grade) is not None:
            return
        if sid=="mams-delhi":
            return self.check_mams()
        if sid not in self.sites or self.options(sid,grade):
            return
        with self.lock:
            if time.monotonic()<self.data[sid].get("next_check",0):
                return
            self.data[sid]["next_check"]=time.monotonic()+3600
        try:
            self.scan(sid)
        except Exception:
            with self.lock:
                self.data[sid].update(status="failed",events=[],hours=[],progress=None,issues=["Source check unavailable."])
    def snapshot(self,sid,grade):
        remote=aws_bridge.snapshot(self,sid,grade)
        if remote is not None:
            return remote
        info=super().snapshot(sid,grade)
        info.pop("next_check",None)
        if info.get("authority")=="unavailable":
            info["authority"]="not checked on this server"
        if sid=="mams-delhi":
            files=getattr(self,"mams_files",[])
            stamp=getattr(self,"mams_checked",None)
            info.update(status="partial" if stamp else "failed",at=stamp,documents=len(files),
                        sources=files+[dict(name="Academic calendar",url="https://agrasenschool.com/pdf/academic_calendar.pdf",kind="Calendar",ocr=False)],
                        issues=["Recent circulars only. Check the school listing for changes." if stamp else "Live circular check unavailable. Calendar references are separate."])
        return info

service=get_service()
assert service.config.auth_mode=="public"
service.config.max_fetch_seconds=2
service.config.max_download_bytes=3000000
service.config.max_pdf_pages=20
service.network=DemoNetwork(service,PublicFeed(),fetch=school_file)
service.judge_demo=True
allowed={"/api/"+path for path in ("winter","config","health","schools","sources","decisions","compare","family/preview","ask","public-updates")}
@app.middleware("http")
async def public_only(request,call_next):
    path=request.url.path
    if path.startswith("/api/") and path not in allowed:
        return JSONResponse({"detail":"Unavailable"},status_code=404)
    if request.method not in ("GET","HEAD","POST") or (request.method=="POST" and path not in allowed):
        return JSONResponse({"detail":"Method unavailable"},status_code=405)
    if request.method=="POST":
        length=request.headers.get("content-length","")
        if not length.isdigit() or int(length)>(40000 if path in ("/api/compare","/api/ask") else 16384):
            return JSONResponse({"detail":"Request too large"},status_code=413)
    ident=aws_bridge.identity.set(request.headers.get("x-vercel-oidc-token",""))
    try:
        return await call_next(request)
    finally:
        aws_bridge.identity.reset(ident)
