"""Answer information requests separately from single-day attendance decisions."""
import re
from datetime import date, timedelta
from urllib.parse import urlsplit


def topic_for(question):
    q = question.casefold()
    if re.search(r"\b(exams?|examinations?|practical|pariksha|test)\b", q):
        return "exam"
    if re.search(r"\b(sources?|evidence|proof|links?)\b", q):
        return "sources"
    if re.search(r"\b(announcements?|circulars?|notices?|updates?)\b", q):
        return "announcements"
    if re.search(r"\b(holidays?|vacations?|winter break|chutti|chhutti)\b", q):
        return "holidays"
    if re.search(r"\b(timings?|hours?|start time|reporting time|what time|kitne baje)\b",q):
        if re.search(r"\b(change\w*|revised|delayed|new|later|shifted)\b",q):
            return "changes"
        if re.search(r"\b(regular|normal|usual|standard)\b",q) or not re.search(
                r"\b(tomorrow|today|kal|aaj|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-\d\d-\d\d)\b",q):
            return "hours"
        return "timing"
    return "attendance"


def respond(service, question, rows, labels, today):
    topic = topic_for(question)
    if not rows or topic == "attendance":
        return None
    links = {}
    facts = {}
    def link(url,name):
        if url and url.startswith("https://") and urlsplit(url).hostname:
            links.setdefault(url,name)

    calendar=None
    heads = {"hours":"Regular school hours","sources":"Official sources",
             "announcements":"Recent announcements","changes":"Timing changes",
             "holidays":"Holiday dates","timing":"Reporting time","exam":"Exams"}
    lines = []
    if topic in ("announcements","holidays","changes"):
        snapshot = service.current_notices()
        notices = [n for n in snapshot if n.get("review_status")=="approved"
                   and n.get("integrity_status")=="current" and n.get("notice_type")!="routine"]
        from .models import Notice,School,Source,DecisionRequest
        from .resolver import resolve_decision
        from .service import clean_record
        all_notices = [Notice.model_validate(clean_record(n)) for n in snapshot] if notices else []
        sources = [Source.model_validate(clean_record(s)) for s in service.store.list("SOURCE")] if notices else []
    for index,(label,d) in enumerate(zip(labels,rows)):
        facts[index]=[]
        refs = d["coverage"]["sources"]
        for src in refs:
            link(src.get("url"),src["name"])
        if topic == "sources":
            for item in d.get("evidence",[]):
                link(item["url"],"Supporting notice")
            continue
        if topic == "hours":
            if d["school_id"]=="mams-delhi" and any(s["id"]=="mams-circulars" and
                    s.get("url")=="https://agrasenschool.com/e_circular.php" for s in refs):
                text="7:50 am to 2:05 pm" if d["grade"]>0 else "8:30 am to 12:30 pm"
                url="https://agrasenschool.com/contact_details.php"
                link(url,"MAMS published hours")
                facts[index].append(dict(name="MAMS published hours",text=text+" IST. General hours only. Reference checked 19 Dec 2026.",url=url,kind="hours",required=True))
            else:
                text="No verified regular hours on file. Check the school timetable."
        elif topic in ("exam","timing"):
            if d["status"]!="confirmed":
                text=("Exam arrangements are unconfirmed. Check the exam timetable directly."
                      if topic=="exam" else "The reporting time for this date is unconfirmed.")
                if d["status"]=="conflict":
                    text="Notices disagree. "+text
            else:
                text=d["headline"]+". "+d["summary"]
                if d.get("start_time"):
                    text+=" Start time "+d["start_time"]+"."
                for item in d.get("evidence",[]):
                    link(item["url"],"Supporting notice")
        else:
            start=date.fromisoformat(d["date"])
            if topic=="announcements":
                start=today-timedelta(days=29)
                stop=today
            elif re.search(r"\b(today|tomorrow|kal|aaj|\d{4}-\d\d-\d\d|\d{1,2} [a-z]+ \d{4})\b",question,re.I):
                stop=start
            else:
                start=today
                stop=start+timedelta(days=89 if topic=="holidays" else 13)
            heads[topic]=dict(announcements="Reviewed announcements",holidays="Holiday search",
                              changes="Timing changes")[topic]+" / "+str(start)+(" to "+str(stop) if stop!=start else "")
            if (topic=="holidays" and d["school_id"]=="mams-delhi"
                    and start<=date(2027,1,15) and stop>=date(2027,1,1)
                    and re.search(r"\bwinter\b",question,re.I)):
                calendar=("Delhi's 2026-27 school calendar lists winter vacation from 1 to 15 January 2027. "
                          "This general schedule does not confirm MAMS class dates or exam exceptions.")
                link("https://www.edudel.nic.in/upload/upload_2025_26/SchoolBranch_Mandatory220WorkingDaysinAcademicYear202627_dt_21012026_57.pdf",
                     "Delhi school calendar 2026-27 (page 1)")
            hits=[]
            school=None
            if notices:
                school=School.model_validate(clean_record(service.store.get("SCHOOL",d["school_id"])))
            for n in sorted(notices,key=lambda x:x["issued_at"],reverse=True):
                if n["source_id"] not in school.source_ids or (n["school_ids"] and d["school_id"] not in n["school_ids"]):
                    continue
                if topic=="announcements" and not str(start)<=n["issued_at"][:10]<=str(stop):
                    continue
                if topic=="holidays" and not re.search(r"\b(holidays?|vacations?|winter break)\b",n["title"],re.I):
                    continue
                if topic=="holidays" and "winter" in question.lower() and "winter" not in n["title"].lower():
                    continue
                relevant=[r for r in n["rules"] if d["grade"] in r["grades"] and "regular" in r["activities"]
                          and (not r.get("school_ids") or d["school_id"] in r["school_ids"])]
                if topic=="changes":
                    relevant=[r for r in relevant if r["field"] in ("start_time","earliest_start","latest_end")]
                if topic=="holidays":
                    relevant=[r for r in relevant if r["field"]=="attendance" and r["value"]=="closed"]
                if not relevant:
                    continue
                day=max(start,date.fromisoformat(n["effective_from"]))
                end=min(stop,date.fromisoformat(n["effective_to"])) if n.get("effective_to") else stop
                if topic=="announcements":
                    day=date.fromisoformat(n["effective_from"])
                    end=day
                if day>end:
                    continue
                result=resolve_decision(DecisionRequest(school_id=d["school_id"],grade=d["grade"],date=day,
                                        mode="live",activity="regular"),school,all_notices,sources)
                if result.status!="confirmed" or n["id"] not in result.applied_notice_ids:
                    continue
                if topic=="holidays" and result.attendance!="closed":
                    continue
                hits.append(f"{day} - {n['title']}")
                original=service.store.get("DOCUMENT",n["document_id"])
                if original and original.get("origin")=="official_website":
                    from .grounded import public_url
                    src=service.store.get("SOURCE",n["source_id"])
                    if src and public_url(original["url"],src):
                        facts[index].append(dict(name=n["title"],text=f"{day} - {n['title']}. {result.summary}",
                                                 url=original["url"],kind="search_result",required=True))
                for item in n["evidence"]:
                    link(item["url"],"Reviewed notice")
                if len(hits)>=3:
                    break
            text="; ".join(hits) if hits else {
                "holidays":"No class-specific holiday dates could be confirmed.",
                "changes":"I couldn't verify a change to school hours. Check before travelling.",
                "announcements":"No recent reviewed class announcements could be confirmed."}[topic]
        lines.append(f"- {label}: {text}")
    if topic=="hours":
        lines.append("\nRegular hours do not confirm attendance on a particular date.")
    if topic=="sources":
        lines.append("These are the registered sources for your family." if links else "No public source links are available.")
        if not any(d.get("evidence") for d in rows):
            lines.append("No reviewed circular supports a date-specific answer yet.")
    if topic in ("announcements","changes","holidays") and any(d["coverage"]["status"]!="fresh" for d in rows):
        lines.append("\nCoverage is incomplete. Please check the official listings below.")
    return dict(_calendar=calendar,_facts=facts,topic=topic,caption=heads[topic],answer="\n".join(lines),
                references=[dict(url=u,name=name) for u,name in links.items()])
