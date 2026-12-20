"""Bounded discovery on explicitly trusted public school websites."""
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import re
import tempfile
from urllib.parse import urljoin, urlsplit, unquote
from .acquisition import canonical_url, download, extract_text, FetchError
from .models import School, Source
from .local_ocr import recognize


def failure_text(exc):
    reason=str(exc)
    if "hostname could not be resolved" in reason:
        return "Could not resolve the website address. Check your network or DNS"
    if re.fullmatch(r"Source returned HTTP \d{3}",reason):
        return reason
    if "OCR" in reason:
        return "Scan needs a readable copy or Windows English OCR"
    if "Sign-in form" in reason or "Private or non-document" in reason:
        return "Skipped a sign-in page"
    if "timed out" in reason:
        return "Request timed out"
    return "Could not read this public source"


@lru_cache(maxsize=4)
def directory(path=None):
    rows=json.loads((path or Path(__file__).with_name("schools.json")).read_text(encoding="utf-8-sig"))
    sites={}
    names=set()
    for item in rows:
        sid=item["id"]
        host=urlsplit(item["home"]).hostname or ""
        domain=host.removeprefix("www.")
        if not domain or domain in names or sid in sites or sid in ("mams-delhi","example-school"):
            raise ValueError("Duplicate campus or invalid domain")
        names.add(domain)
        hosts=[domain,"www."+domain]
        root=canonical_url(item["home"],hosts)
        key="public-"+sid
        authority=item.get("authority")
        if authority and (authority!="delhi-doe" or item["state"]!="Delhi" or item["district"]!="Delhi"):
            raise ValueError("Unregistered authority")
        metadata=dict(state=item["state"],district=item["district"])
        school=School(id=sid,name=item["name"],source_ids=[key]+([authority] if authority else []),**metadata)
        source=Source(id=key,name=item["name"]+" official website",url=root,school_id=sid,kind="school",
                      allowed_hosts=hosts,coverage_review_required=True,
                      coverage_note="Public pages only. Embedded and private material may be unavailable.",**metadata)
        sites[sid]=dict(school=school.model_dump(mode="json"),source=source.model_dump(mode="json",exclude={"version"}),
                        authority=authority,aliases=item.get("aliases",[]),seeds=item.get("seeds",{}),
                        minimum=item.get("min_grade",-2),maximum=item.get("max_grade",12),
                        alternatives=item.get("alternatives",[]))
    return sites


CATEGORIES={
    "Exams":r"\b(?:exams?|examinations?|date\s*sheets?|assessments?|unit tests?|periodic tests?|pre\s*boards?)\b",
    "Timings":r"\b(?:time\s*tables?|timings?|school hours|reporting time|bell schedule)\b",
    "Calendar":r"\b(?:calendar|calender|almanac|holidays?|vacations?|breaks?)\b",
    "Circulars":r"\bcirculars?\b",
    "Notices":r"\b(?:announcements?|updates?|notices?|news|notification[s]?|closure|closed|resumption|hybrid|ptm|online classes|suspend\w*)\b"
}
PRIVATE=re.compile(r"(?:log[\W_]*in|sign[\W_]*in|portal|whatsapp|wa\.me|password|logout|register|pay(?:ment|fee)|admission|recruit|vacanc|wp-admin|wp-json|account|student[\W_]*zone|private|token=|auth=|captcha|helpline)",re.I)
IMAGE=re.compile(r"\.(?:png|jpe?g)$",re.I)
def category(value):
    words=re.sub(r"[_./-]+"," ",unquote(value)).lower()
    return next((k for k,pattern in CATEGORIES.items() if re.search(pattern,words)),None)

def public_path(value):
    decoded=unquote(unquote(value))
    return not PRIVATE.search(decoded) and not re.search(r"[\x00-\x1f\\]|(?:^|/)\.\.(?:/|$)",decoded)


class Page(HTMLParser):
    """Extract visible blocks, links, table row context and document embeds."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links=[]
        self.lines=[]
        self.buffer=[]
        self.anchor=None
        self.skip=0
        self.private=False
        self.section=""
        self.heading=False
        self.title=""
        self.tables=[]
        self.table=None
        self.row=None
        self.cell=None
    def flush(self):
        txt=" ".join(" ".join(self.buffer).split())
        if txt:
            self.lines.append(txt)
            if self.heading:
                self.section=txt[:200]
                if not self.title:
                    self.title=self.section
        self.buffer=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="input" and (a.get("type") or "").lower()=="password":
            self.private=True
        if tag in ("style","script","noscript","svg","template","form"):
            self.skip+=1
        if self.skip:
            return
        if tag in ("title","p","li","tr","article","section","h1","h2","h3","h4","br","div"):
            self.flush()
        if tag in ("title","h1","h2","h3","h4"):
            self.heading=True
        if tag=="table":
            self.table=dict(section=self.section,rows=[])
            self.tables.append(self.table)
        if tag=="tr" and self.table is not None:
            self.row=[]
            self.table["rows"].append(self.row)
        if tag in ("td","th") and self.row is not None:
            self.cell=[]
            if a.get("colspan","1")!="1" or a.get("rowspan","1")!="1":
                self.table["merged"]=True
        if tag=="a" and a.get("href"):
            self.anchor=[a["href"],[a.get("title") or "",a.get("aria-label") or ""]," ".join(self.buffer)[-180:]]
        if tag in ("img","embed","iframe","object"):
            src=a.get("data-src") or a.get("src") or a.get("data")
            alt=a.get("alt") or a.get("title") or ""
            if self.anchor and alt:
                self.anchor[1].append(alt)
            if src and (tag!="img" or not re.search(r"logo|banner|icon|avatar|gallery|sprite",src,re.I)):
                self.links.append((src,alt or self.section,tag))
    def handle_data(self,text):
        if self.skip:
            return
        self.buffer.append(text)
        if self.cell is not None:
            self.cell.append(text)
        if self.anchor:
            self.anchor[1].append(text)
    def handle_endtag(self,tag):
        if tag in ("style","script","noscript","svg","template","form"):
            self.skip=max(0,self.skip-1)
        if self.skip:
            return
        if tag in ("td","th") and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell=None
        if tag=="tr":
            self.row=self.cell=None
        if tag=="table":
            self.table=self.row=self.cell=None
        if tag=="a" and self.anchor:
            href,parts,before=self.anchor
            label=" ".join(" ".join(parts).split())
            if not label or re.fullmatch("click here|view|download|read more.*|pdf|here",label,re.I):
                label=before.strip() or self.section or label
            self.links.append((href,label[:240],tag))
            self.anchor=None
        if tag in ("title","p","li","tr","article","section","h1","h2","h3","h4","div"):
            self.flush()
        if tag in ("title","h1","h2","h3","h4"):
            self.heading=False

def parse_page(data):
    page=Page()
    page.feed(data.decode("utf-8",errors="replace"))
    page.close()
    page.flush()
    if page.private:
        raise FetchError("Sign-in form encountered")
    return page


def read_original(result,settings):
    if result.content_type in ("text/html","application/xhtml+xml"):
        page=parse_page(result.content)
        text="\n".join(page.lines)
        if len(text)>settings.max_document_chars:
            raise FetchError("Oversize HTML page")
        return text,page,False
    image=result.content_type in ("image/png","image/jpeg")
    if not image:
        text,pages=extract_text(result,settings)
        if result.content_type=="text/plain":
            return text,None,False
        if text:
            return text,None,False
    if getattr(settings,"auth_mode","")=="public":
        raise FetchError("No embedded text. Check the scanned source.")
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/("image.png" if image else "scan.pdf")
        if isinstance(result.content,bytes):
            path.write_bytes(result.content)
        else:
            result.content.seek(0)
            path.write_bytes(result.content.read())
        recognized,error=recognize(path,45)
        if error or not recognized or (not image and len(recognized)!=pages):
            raise FetchError("OCR unavailable")
        text="\n".join(t for t in recognized if t)
        if len(text.strip())<30 or len(text)>settings.max_document_chars:
            raise FetchError("OCR incomplete")
        return text,None,True


def collect(site,settings,stop,fetch=None,limit=24,progress=None,reader=None):
    """Visit only registered domains. Return partial success even if one link breaks."""
    source=dict(site["source"],public_media=True)
    home=source["url"]
    queue=[]
    known=set()
    sources=[]
    originals=[]
    issues=[]
    total=0
    def enqueue(link,label,depth,base,kind=None,tag="a"):
        if not link or link.startswith(("#","mailto:","tel:","javascript:","data:")) or not public_path(link+" "+label):
            return
        absolute=urljoin(base,link.strip().replace(" ","%20"))
        path=urlsplit(absolute).path
        if re.search(r"\.(?:js|css|exe|zip|docx?|xlsx?|mp[34]|webp|gif|svg|ico|woff2?)$",path,re.I):
            return
        file=bool(IMAGE.search(path) or path.lower().endswith(".pdf"))
        found=category(label+" "+path)
        if not found and not kind:
            return
        if depth>1 and not file and not found and not re.search(r"\b(?:class|grade|schedule|next|session|result|revised|reopen|[12]\d{3})\b",label,re.I):
            return
        if tag=="img" and not found and not (kind and re.search("notice|exam|circular|calendar|schedule",path,re.I)):
            return
        try:
            url=canonical_url(absolute,source["allowed_hosts"])
        except ValueError:
            if tag in ("iframe","embed","object") or (file and found):
                issues.append("External resource outside registered domain")
            return
        if url in known or len(known)>=260:
            return
        known.add(url)
        selected=found or kind
        queue.append((url,label or selected,depth,selected))
    enqueue(home,"School website",0,home,"Home")
    for label,path in site["seeds"].items():
        enqueue(path,label,1,home,label)
    attempts=0
    while queue and attempts<limit and total<42_000_000:
        attempts+=1
        if attempts>1 and (reader or getattr(settings,"auth_mode","")=="public"):
            queue.sort(key=lambda row: (0 if row[2]==1 else 1,0 if row[3] in ("Calendar","Timings") else 1))
        if stop.is_set():
            break
        url,label,depth,kind=queue.pop(0)
        result=None
        if progress:
            progress(sources,originals,issues,attempts,label)
        try:
            if not public_path(url):
                continue
            result=(fetch or download)(url,source,settings)
            final=canonical_url(result.url,source["allowed_hosts"])
            if not public_path(final) or result.fingerprint()!=result.sha256:
                raise FetchError("Unexpected public resource")
            total+=result.size()
            text,page,ocr=(reader or read_original)(result,settings)
            if depth or (page and re.search(r"\b(?:classes|class|grade|students)\b",text,re.I) and re.search(r"\b20\d\d\b",text) and category(text)):
                if not depth:
                    kind="Notices"
                sources.append(dict(name=label[:135],url=final,kind=kind,ocr=ocr))
                if text:
                    originals.append(dict(url=final,title=label[:220],kind=kind,text=text,tables=page.tables if page else [],
                                          digest=hashlib.sha256(text.encode()).hexdigest(),ocr=ocr))
            if page and depth<3:
                for target,name,tag in page.links[:2000]:
                    try:
                        enqueue(target,name,depth+1,final,None if depth==0 else kind,tag)
                    except (ValueError,UnicodeError):
                        continue
        except Exception as exc:
            reason=failure_text(exc)
            if reader and "OCR" in str(exc):
                reason="Scan awaiting Textract or manual review"
            issues.append(reason+" · "+label[:75])
        finally:
            if result and hasattr(result.content,"close"):
                result.content.close()
    if queue:
        issues.append("Scan limit reached")
    return sources,originals,list(dict.fromkeys(issues))[:15]
