"""Shared local public monitoring, per-campus sources and class-specific replies."""
import re
import threading
from datetime import datetime,timedelta
from .automatic import IST
from urllib.parse import urljoin
from .acquisition import canonical_url
from .public_sites import directory,collect,public_path
from .public_review import direct,ergo,verified,seasonal_hours,check_revisions
from .class_review import describe
from .calendar_sources import school_plans
from .repository import ConflictError

def now():
    return datetime.now(IST)


class CampusNetwork:
    def __init__(self,service,feed,sites=None,fetch=None):
        self.service=service
        self.feed=feed
        self.sites=directory() if sites is None else sites
        self.lock=threading.RLock()
        self.fetch=fetch
        self.data={}
        self.active=set()
        self.memo={}
        for sid,site in self.sites.items():
            for kind,record in (("SCHOOL",site["school"]),("SOURCE",site["source"])):
                old=service.store.get(kind,record["id"])
                if old:
                    fields=("url","allowed_hosts","school_id") if kind=="SOURCE" else ("name","source_ids")
                    if any(old.get(k)!=record.get(k) for k in fields):
                        raise ValueError("Campus conflicts with a saved registry entry")
                else:
                    service.store.put(kind,record["id"],record,0)
            start=site["source"]["url"]
            manual=[]
            for category,path in site["seeds"].items():
                url=canonical_url(urljoin(start,path),site["source"]["allowed_hosts"])
                if public_path(url):
                    manual.append(dict(name=category,url=url))
            self.data[sid]=dict(status="waiting",home=start,manual=manual,
                name=site["school"]["name"],sources=[],events=[],issues=[],at=None)
    def options(self,sid,grade):
        site=self.sites.get(sid)
        if not site or grade is None or site.get("minimum",-2)<=grade<=site.get("maximum",12):
            return []
        return [dict(id=k,name=self.sites[k]["school"]["name"],url=self.sites[k]["source"]["url"])
                for k in site.get("alternatives",[]) if k in self.sites]

    def watch(self,sid,grade=None):
        if self.options(sid,grade):
            return
        if sid=="mams-delhi":
            self.feed.mams_enabled.set()
        if sid not in self.sites:
            return
        with self.lock:
            if sid in self.active:
                return
            self.active.add(sid)
            threading.Thread(target=self.loop,args=(sid,),name="monitor-"+sid,daemon=True).start()
    def loop(self,sid):
        while not self.feed.stop.is_set():
            try:
                self.scan(sid)
            except Exception as exc:
                print("School scan failed",sid,type(exc).__name__,flush=True)
                with self.lock:
                    self.data[sid].update(status="failed",events=[],hours=[],progress=None,issues=["Scan interrupted. Retrying later."])
            self.feed.stop.wait(3600)
    def scan(self,sid):
        site=self.sites[sid]
        with self.lock:
            self.data[sid].update(status="checking",sources=[],events=[],hours=[],plans=[],issues=[],at=None,
                                  progress="Starting scan",documents=0,ocr=0,ergo=0,held=0)
        def publish(links,documents,issues,attempt,label):
            with self.lock:
                self.data[sid].update(sources=list(links),documents=len(documents),issues=issues[:15],
                    ocr=sum(int(d["ocr"]) for d in documents),
                    progress=(f"Reading page or file {attempt} · {label[:70]}" if attempt else label))
        links,documents,issues=collect(site,self.service.config,self.feed.stop,self.fetch,limit=getattr(self,"scan_limit",24),progress=publish)
        publish(links,documents,issues,0,"Checking dates and classes")
        events=[]
        hours=[]
        plans=[]
        reviews=0
        seen=set()
        for doc in documents:
            if self.feed.stop.is_set():
                return
            hours.extend(seasonal_hours(doc))
            plans.extend(school_plans(doc))
            digest=doc["digest"]
            if digest in seen:
                continue
            seen.add(digest)
            local=direct(doc)
            key=(sid,digest,doc["url"])
            text=doc["text"]
            eligible=(self.feed.use_ergo and not doc["ocr"] and len(text)<=18000
                      and re.search(r"\b(?:class(?:es)?|grade[s]?|students|nursery|std)\b",text,re.I)
                      and re.search(r"\b20\d\d\b",text) and not re.search(r"@|\b(?:password|login|mobile number)\b",text,re.I))
            if eligible:
                if key not in self.memo and self.feed.reserve_call():
                    publish(links,documents,issues,0,"Ergo is checking a document")
                    try:
                        self.memo[key]=ergo(doc,self.service.config)
                    except Exception:
                        self.memo[key]=None
                if key in self.memo:
                    suggestions=self.memo[key]
                    if suggestions is None:
                        issues.append("An Ergo check failed. Only local evidence is available.")
                    else:
                        reviews+=1
                        local.extend(suggestions)
                else:
                    issues.append("Session review budget reached. Using local checks.")
            events+=local
        accepted=verified(check_revisions(events,documents))
        at=now().isoformat()
        status="failed" if not links else "partial" if issues else "scanned"
        key=site["source"]["id"]
        store=self.service.store
        row=store.get("SOURCE",key)
        if row["url"]!=site["source"]["url"] or row["allowed_hosts"]!=site["source"]["allowed_hosts"]:
            raise ConflictError("Source changed")
        row.update(status="error" if status=="failed" else "changed",pending_review=True,
                   last_checked_at=at,coverage_review_required=True,
                   known_links=[x["url"] for x in links],last_error=issues[0] if issues else None)
        if status=="scanned":
            row["last_success_at"]=at
        store.put("SOURCE",key,row,row["version"])
        with self.lock:
            self.data[sid].update(sources=links,events=accepted,hours=hours,plans=plans[:250],at=at,issues=list(dict.fromkeys(issues))[:16],
                        status=status,progress=None,documents=len(documents),ocr=sum(int(d["ocr"]) for d in documents),
                        ergo=reviews,held=sum(1 for d in documents if not any(e["url"]==d["url"] for e in accepted)))
    def snapshot(self,sid,grade):
        choices=self.options(sid,grade)
        if choices:
            return dict(status="choose",name=self.sites[sid]["school"]["name"],home=self.sites[sid]["source"]["url"],
                        choices=choices,sources=[],issues=[],events=[],hours=[],at=None)
        if sid=="mams-delhi":
            view=self.feed.snapshot()["mams-circulars"]
            status={"finished":"scanned","partial":"partial","waiting":"waiting","checking":"checking"}.get(view["state"],"failed")
            info=dict(status=status,home="https://agrasenschool.com/e_circular.php",name="MAMS, Pitampura",
                      sources=[],events=[],issues=[],at=view.get("at"))
        else:
            with self.lock:
                info=dict(self.data[sid])
                info["events"]=[e for e in info["events"] if e["grade"]==grade]
        info["plans"]=[p for p in info.get("plans",[]) if grade in p["grades"]]
        info["hours"]=[r for r in info.get("hours",[]) if grade in r["grades"]]
        if info["at"] and now()-datetime.fromisoformat(info["at"])>timedelta(hours=2):
            info.update(status="stale",events=[],hours=[])
        if info["status"] in {"failed","stale","waiting","checking"}:
            info["plans"]=[]
        extra=[]
        authority=self.feed.snapshot()["delhi-doe"]
        applies=sid=="mams-delhi" or self.sites[sid].get("authority")=="delhi-doe"
        if applies:
            info["authority"]=authority["state"]
            if authority.get("at") and now()-datetime.fromisoformat(authority["at"])>timedelta(hours=2):
                info["authority"]="stale"
        for f in self.feed.current():
            if f.get("authority") and info.get("authority")!="finished":
                continue
            if not f.get("authority") and info["status"] in ("stale","failed"):
                continue
            if grade not in f["grades"]:
                continue
            if sid!="mams-delhi" and not (f.get("authority") and self.sites[sid].get("authority")=="delhi-doe"):
                continue
            if f.get("issue") and sid!="mams-delhi":
                continue
            kind={"holiday":"closed","leave":"closed","resume":"physical","time":"timing"}.get(f["kind"],f["kind"])
            extra.append(dict(kind=kind,grade=grade,grades=[grade],day=f["day"],conflict=bool(f.get("issue")),title=describe(f),
                        quote=f["quote"],url=f["url"],method="Checked circular",times=[f["at"]] if f["at"] else []))
        # Authorities supplement the right jurisdiction only, never another school's statements.
        info["events"]=verified([dict(e,grades=[grade]) for e in info["events"]+extra])
        return info


def answer(network,question,decisions,labels,day,topic):
    """Resolve mixed families independently. Never share a campus excerpt with another child."""
    if not any(d["school_id"] in network.sites for d in decisions):
        return
    proof=[]
    lines=[]
    references={}
    problems=False
    explicit=bool(re.search(r"\b(?:20\d\d-\d\d-\d\d|\d{1,2} [a-z]+ 20\d\d|today|tomorrow|kal|aaj)\b",question,re.I))
    listing=topic in ("announcements","sources","hours","holidays","changes") and not explicit
    if topic=="exam" and not explicit:
        listing=True
    meeting=bool(re.search(r"\bptm\b|parent[- ]teacher meeting",question,re.I))
    for index,(d,label) in enumerate(zip(decisions,labels),1):
        sid=d["school_id"]
        if sid not in network.sites and sid!="mams-delhi":
            lines.append(f"- {label}: No monitored public website.")
            continue
        network.watch(sid,d['grade'])
        info=network.snapshot(sid,d["grade"])
        title=info["name"]
        references[info["home"]]=title
        if info["status"]=="choose":
            for choice in info["choices"]:
                references[choice["url"]]=choice["name"]
            lines.append(f"- {label}: Choose the campus for this class in School notices before checking attendance.")
            continue
        preferred={"exam":["Exams"],"hours":["Timings"],"timing":["Timings"],"holidays":["Calendar"],
                   "announcements":["Notices","Circulars"]}.get(topic,[])
        links=sorted(info["sources"],key=lambda s:s["kind"] not in preferred)
        if not links:
            for link in info.get("manual",[]):
                references[link["url"]]=title+" · "+link["name"]+" (unchecked)"
        for link in links[:5]:
            references[link["url"]]=title+" · "+link["name"]
        found=[]
        for e in info["events"]:
            if not listing and e["day"]!=day:
                continue
            if listing and topic!="sources" and e["day"]<str(now().date()-(timedelta(days=30) if topic=="announcements" else timedelta())):
                continue
            if meeting and e["kind"]!="meeting":
                continue
            if topic=="attendance" and not meeting and e["kind"] in ("exam","cancelled","meeting","notice"):
                continue
            if topic=="exam" and e["kind"] not in ("exam","cancelled"):
                continue
            if topic in ("hours","timing","changes") and e["kind"]!="timing":
                continue
            if topic=="holidays" and (e["kind"]!="closed" or not re.search(r"holiday|vacation|break",e["quote"],re.I)):
                continue
            found.append(e)
        details=[]
        if topic=="hours" and listing:
            for j,e in enumerate(info["hours"][:3],1):
                ref=f"C{index}.{j}"
                proof.append(dict(id=ref,kind="hours",name=title+" · "+e["method"],url=e["url"],text=e["quote"]))
                details.append(e["quote"]+f" [{ref}]")
            if len({r["quote"] for r in info["hours"]})>1:
                details.append("Multiple timetables are listed. Verify the current schedule with the school.")
                problems=True
            if details:
                details.append("These are general hours. A particular day's schedule may differ.")
            found=[]
        if topic=="sources":
            details.append("Public source links are listed below.")
        else:
            for j,e in enumerate(sorted(found,key=lambda e:e["day"],reverse=topic=="announcements")[:4],1):
                ref=f"C{index}.{j}"
                proof.append(dict(id=ref,kind="notice",name=title+" · "+e["method"],url=e["url"],text=e["quote"]))
                details.append(("Conflicting sources. " if e["conflict"] else "")+e["quote"]+f" [{ref}]")
                if e.get("correction"):
                    references[e["correction"]]=title+" · Correction requiring review"
                problems|=e["conflict"]
        if not details:
            if info["status"] in ("checking","waiting"):
                details.append("Checking public pages. The school panel updates automatically.")
            elif info["status"] in ("failed","stale"):
                details.append("The public website could not be checked recently.")
            else:
                details.append("No checked statement matches this class and question. See the school links below.")
        if info["status"]=="partial" or info.get("authority","finished")!="finished":
            details.append("Public coverage is incomplete.")
        lines.append(f"- {label} · {title}: "+" ".join(details))
    caption={"exam":"Examinations","hours":"Regular timings","announcements":"Public announcements",
             "sources":"School sources","holidays":"Holidays","changes":"Timing changes"}.get(topic,"School updates")
    return dict(engine="public_schools",verification="source_excerpts",answer="\n".join(lines),
          topic=topic,date=day,activity=decisions[0]["activity"],mode="live",decisions=[],labels=labels,
          caption=caption+("" if listing else " / "+day),proof=proof,related=[],ai_fallback=False,
          references=[dict(url=u,name=n) for u,n in references.items()],follow_ups=["Show me the official sources."],
          warning="Sources disagree. Contact the school." if problems else
           (None if listing else "Public excerpts alone do not confirm attendance. Check with the school before travelling."))
