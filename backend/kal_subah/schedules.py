"""Per-request school plans. A plan cannot change a decision, its release or its audit trail."""
from datetime import date, timedelta
from typing import Annotated, Literal
import re
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .calendar_sources import DAYS, HOURS, ALMANAC, MODE, CONTACT, indexed

Day=Annotated[str,Field(pattern=r"^20\d\d-\d\d-\d\d$")]
Clock=Annotated[str,Field(pattern="^"+HOURS+"$")]
Entry=tuple[Literal["closed","working","remote","exam"],Day,Day]


class Timetable(BaseModel):
    model_config=ConfigDict(extra="forbid")
    first:Day
    last:Day
    days:list[Annotated[int,Field(ge=1,le=7,strict=True)]]=Field(default_factory=list,max_length=7)
    start:Clock|None=None
    end:Clock|None=None
    entries:list[Entry]=Field(default_factory=list,max_length=100)

    @model_validator(mode="after")
    def validate_range(self):
        if not 0<=(date.fromisoformat(self.last)-date.fromisoformat(self.first)).days<=366:
            raise ValueError("Choose a term of up to one year.")
        if len(set(self.days))!=len(self.days) or not (self.entries or self.days):
            raise ValueError("Select school days or enter calendar dates.")
        if self.end and (not self.start or self.start>=self.end):
            raise ValueError("Check the start and end times.")
        for _,a,b in self.entries:
            if not date.fromisoformat(self.first)<=date.fromisoformat(a)<=date.fromisoformat(b)<=date.fromisoformat(self.last):
                raise ValueError("Calendar dates must be in the selected term.")
        return self


def clock(v):
    h,m=map(int,v.split(":"))
    return f"{h%12 or 12}:{m:02d} {'pm' if h>=12 else 'am'}"


def pretty(day):
    return date.fromisoformat(day).strftime("%a, %d %b %Y")


def source(name,text,url=None):
    return dict(name=name,text=text,url=url)


def snapshot(network,sid,grade,watch=False):
    if not network or sid not in {*network.sites,"mams-delhi"}:
        return {}
    if watch:
        network.watch(sid,grade)
    return network.snapshot(sid,grade)


def exceptions(d,info,t):
    rows=[(a,b,kind,source("Your calendar",f"{kind.title()} · {a} to {b}")) for kind,a,b in (t or {}).get("entries",[])]
    for a,b,name,url in indexed(d["school_id"],d["grade"]):
        rows.append((a,b,"closed",source("School calendar",f"{name} · {pretty(a)}",url)))
    for p in info.get("plans",[]):
        if p["kind"]=="closed" and d["grade"] in p["grades"]:
            rows.append((p["first"],p["last"],"closed",source("School calendar",p["quote"],p["url"])))
    return rows


def plan(d,info,t=None):
    """Explain a normal timetable only when stronger evidence does not block it."""
    if d["status"]=="confirmed" or d.get("mode","live")!="live" or info.get("status")=="choose":
        return None
    day,grade,sid=d["date"],d["grade"],d["school_id"]
    when=date.fromisoformat(day)
    dow=when.isoweekday()
    weekday=DAYS[dow-1]
    def result(kind,title,text,refs=(),note="Check for later changes before travelling."):
        refs=list(refs)
        if d["activity"]=="regular" and kind not in ("hold","expired"):
            exam_notes=[e for e in info.get("events",[]) if e["day"]==day and e["grade"]==grade and e["kind"] in ("exam","cancelled")]
            if exam_notes:
                text+=" A separate exam notice covers this date. Check the Exams tab."
                refs.append(source("Exam notice",exam_notes[0]["quote"],exam_notes[0]["url"]))
            elif t and any(k=="exam" and a<=day<=b for k,a,b in t.get("entries",[])):
                text+=" Your calendar also lists an exam that day. Check the exam timetable separately."
                refs.append(source("Your calendar","Exam on "+day))
        return dict(kind=kind,title=title,text=text.strip(),sources=refs[:6],note=note)
    reasons={r["code"] for r in d.get("reasons",[])}
    if d["status"] in ("conflict","needs_confirmation") or reasons.intersection({
        "physical_classes_prohibited","notice_pending_review","notice_integrity_changed",
        "unresolved_relationship","relationship_cycle","no_automatic_reinstatement",
        "changed_notice_retired","issuer_scope_mismatch","source_scope_mismatch","duplicate_notice_id",
        "explicit_withdrawal","explicit_confirmation_required","missing_attendance_instruction"}) or d.get("applied_notice_ids"):
        note="A school instruction needs checking before the normal timetable can be used."
        if "physical_classes_prohibited" in reasons:
            note="A restriction on in-person classes affects this date. An online class needs a separate instruction."
        if d["status"]=="conflict":
            note="The school instructions disagree. The regular timetable cannot resolve the difference."
        return result("hold","Check the latest notice",note,
                      [source("School notice",e["quote"],e.get("url")) for e in d.get("evidence",[])],"Ask the school which instruction applies.")
    valid=t if t and t["first"]<=day<=t["last"] else None
    dated=[(kind,ref) for a,b,kind,ref in exceptions(d,info,valid) if a<=day<=b]
    events=[e for e in info.get("events",[]) if e["day"]==day and e["grade"]==grade]
    exam=d["activity"]=="exam"
    allowed={"exam","cancelled"} if exam else {"physical","closed","remote","hybrid","timing"}
    relevant=[e for e in events if e["kind"] in allowed]
    if relevant:
        refs=[source(e.get("method","School notice"),e["quote"],e["url"]) for e in relevant]
        modes={e["kind"] for e in relevant if e["kind"]!="timing"}
        if any(e.get("conflict") for e in relevant) or len(modes)>1:
            return result("hold","Notices disagree","The dated notices conflict. Check the originals with the school.",refs,"")
        titles={"closed":"Notice about a closure","physical":"In-person classes listed","hybrid":"Hybrid classes listed",
                "remote":"Online classes listed","exam":"Exam notice","cancelled":"Exam change","timing":"Updated timings"}
        kind=next(iter(modes),"timing")
        return result("notice",titles[kind]," ".join(dict.fromkeys(e["quote"] for e in relevant[:2])),refs,
                      "Check the original notice for exceptions and later changes.")
    if exam:
        refs=[r for k,r in dated if k=="exam"]
        if refs:
            return result("exam","Exam on your calendar","Your calendar lists an exam. Use the exam timetable for reporting time, even if regular classes change.",refs)
        return result("exam","Check the exam timetable","A regular class day or holiday does not determine exam attendance. No matching exam entry is available for this date.",[],
                      "Add the exam date in Timetable & calendar or check the school’s exam notice.")
    calendar=[(k,r) for k,r in dated if k!="exam"]
    kinds={k for k,r in calendar}
    if len(kinds)>1:
        return result("hold","Calendars disagree","Different entries cover this date. Check the school calendar before using your regular timetable.",[r for k,r in calendar],"")
    if kinds:
        refs=[r for k,r in calendar]
        selected=next(iter(kinds))
        if selected=="closed":
            reason=next((r["text"].split(" · ")[0] for r in refs if r["url"]), "Your saved calendar marks a day off")
            return result("closed","No regular classes planned",reason.rstrip(".")+". Exam arrangements are separate.",refs,"Check for any special sessions.")
        if selected=="remote":
            return result("remote","Online classes planned","Your calendar lists online classes for this date.",refs)
        return result("working","Special school day","Your calendar marks this as a working day. Check the special schedule for timings.",refs)
    plans=[p for p in info.get("plans",[]) if p["kind"]=="weekly" and grade in p["grades"]
           and p["first"]<=day<=p["last"] and dow in p["days"]]
    weekly=valid and valid["days"]
    refs=[source("School timetable",p["quote"],p["url"]) for p in plans]
    times={(p["start"],p["end"]) for p in plans if p["start"]}
    if weekly:
        refs.append(source("Your timetable",", ".join(DAYS[n-1] for n in sorted(weekly))+f". Valid {valid['first']} to {valid['last']}."))
        if valid.get("start"):
            if valid.get("end") or not any(a==valid["start"] for a,b in times):
                times.add((valid["start"],valid.get("end")))
        if dow not in weekly:
            if plans:
                return result("hold","Timetables disagree",f"The school lists {weekday} classes but your saved timetable does not.",refs,"Check the current class timetable.")
            return result("off","No regular classes planned",f"{weekday} is outside your saved school week. Special sessions and exams may still run.",refs)
    if len(times)>1:
        return result("hold","Timings differ","The timetables give different times. Check the current one before leaving.",refs,"")
    mams=sid=="mams-delhi" and "2026-04-01"<=day<="2027-03-31"
    hour_text=""
    if times:
        start,end=next(iter(times))
        hour_text="Timetable hours are "+clock(start)+" to "+clock(end)+" IST." if end else "The timetable starts at "+clock(start)+" IST."
    elif mams:
        span="7:50 am to 2:05 pm" if grade>0 else "8:30 am to 12:30 pm"
        hour_text="Usual school hours are "+span+" IST."
        refs.append(source("MAMS published hours",hour_text,CONTACT))
    elif info.get("hours"):
        h=info["hours"][0]
        hour_text="Published hours by season: "+h["quote"]+"."
        refs.append(source("Published timetable",h["quote"],h["url"]))
    if weekly or plans:
        origin="your saved timetable" if weekly else "the school timetable"
        return result("scheduled","Regular classes scheduled",f"{weekday} is a school day on {origin}. "+hour_text,refs,
                      "Based on the timetable. Check for last-minute changes." if info.get("status") not in ("failed","stale") else
                      "Live notice check unavailable. Check for changes with the school.")
    if t and not valid:
        return result("expired","Outside the saved term",f"Your timetable covers {pretty(t['first'])} to {pretty(t['last'])}. "+hour_text,refs,"Update the dates in Timetable & calendar.")
    if mams:
        page=(when.month-4)%12+1
        refs.insert(0,source("MAMS annual calendar",when.strftime("%B %Y")+" · Check the class entries for this day.",ALMANAC+f"#page={page}"))
        if "2026-11-19"<=day<="2026-12-24" and dow<=5:
            refs.append(source("MAMS circular 52 · 18 Nov 2026","Physical classes resumed on 19 November. Students were asked to follow their timetables.",MODE))
            detail=f"If {weekday} is a class day, MAMS’s usual plan is in person. "+hour_text
            if when.month==12:
                detail+=" The school calendar lists Christmas on Friday, 25 December."
            return result("conditional","Check the class timetable",detail,refs,
                          "Save the class days once to check this automatically. Check for later notices before travelling.")
    if not refs and not info and not valid:
        return None
    known=hour_text or "The available records do not specify the regular class days."
    return result("missing","Class timetable needed",known,refs,
                  "Add the class timetable in My Children to check this weekday automatically.")


def attach(d,network,timetable=None,watch=False):
    info=snapshot(network,d["school_id"],d["grade"],watch)
    record=plan(d,info,timetable)
    if record:
        d["plan"]=record
    return d



def answer(question,rows,labels,tables,infos,topic,today,next_check):
    """Use the same facts for the chat and the child's card, including mixed families."""
    if not rows or topic in ("sources","announcements","changes") or re.search(r"\bptm\b|parent.teacher meeting",question,re.I):
        return
    specific=bool(re.search(r"\b(?:tomorrow|today|aaj|kal|parso|20\d\d-\d\d-\d\d|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s+\d{1,2}(?:st|nd|rd|th)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b",question,re.I))
    weekly=bool(re.search(r"\b(?:time\s*table|schedule|school days|which days|what days|calendar)\b",question,re.I)) and not specific and topic=="attendance"
    holiday_list=topic=="holidays" and not specific
    next_day=bool(re.search(r"\b(?:next (?:regular )?(?:school|working|class) day|when (?:is|do|does) .{0,30}next (?:have )?(?:class|school))\b",question,re.I)) and topic=="attendance"
    if not (holiday_list or weekly or any(tables) or topic in ("attendance","exam","timing","holidays")):
        return
    if topic=="exam" and not specific and not any(tables) and not re.search(r"still|regular|suspended",question,re.I):
        return
    listing=weekly or holiday_list or next_day or topic=="hours"
    all_lines=[]
    proof=[]
    links={}
    notes=[]
    meaningful=False
    for i,(d,label,t,info) in enumerate(zip(rows,labels,tables,infos),1):
        refs=[]
        day=d["date"]
        if info.get("status")=="choose":
            text="Select the correct junior campus in School notices first."
        elif next_day:
            text="Add your class timetable to look up the next school day."
            meaningful=True
            if t or info.get("plans"):
                text="No regular school day was found in the next 60 days within the timetable dates."
                for step in range(1,61):
                    candidate=str(today+timedelta(days=step))
                    row=next_check(d,candidate)
                    if row["status"]=="confirmed":
                        if row["attendance"]=="closed":
                            continue
                        text=pretty(candidate)+". "+row["headline"]+". "+row["summary"]
                        refs=[source("Reviewed notice",e["quote"],e.get("url")) for e in row.get("evidence",[])]
                        break
                    record=plan(row,info,t)
                    if record and record["kind"]=="notice" and any(e["day"]==candidate and e["kind"]=="closed" for e in info.get("events",[])):
                        continue
                    if record and record["kind"] in ("scheduled","working","remote","notice","hold"):
                        refs=record["sources"]
                        text=pretty(candidate)+" — "+record["title"]+". "+record["text"]+" "+record["note"]
                        break
        elif holiday_list:
            found=[(a,b,r) for a,b,k,r in exceptions(d,info,t) if k=="closed" and b>=str(today)]
            for e in info.get("events",[]):
                if e["day"]>=str(today) and e["grade"]==d["grade"] and e["kind"]=="closed" and not e.get("conflict") and re.search(r"holiday|vacation|break",e["quote"],re.I):
                    found.append((e["day"],e["day"],source("School notice",e["quote"],e["url"])))
            if re.search(r"\bwinter\b",question,re.I):
                found=[x for x in found if x[0][5:7] in {"12","01"} or x[1][5:7]=="01"]
            items={}
            for a,b,r in sorted(found,key=lambda v:(v[0],v[1])):
                name=r["text"].split(" · ")[0] if r["name"]=="School calendar" and " · " in r["text"] else "Holiday"
                if (a,b) not in items or name!="Holiday":
                    items[(a,b)]=(name,r)
            lines=[]
            for (a,b),(name,r) in list(items.items())[:8]:
                lines.append(name+" on "+pretty(a)+(" through "+pretty(b) if a!=b else ""))
                refs.append(r)
            text=(". ".join(lines)+". These are calendar entries. Check any separate exam dates." if lines else "Add holiday dates from the school calendar in My Children.")
            if d["school_id"]=="mams-delhi" and "2026-11-01"<=str(today)<="2027-01-31":
                text+=" The MAMS almanac marks a winter break across December and January. Check the date grid for the exact start and return days."
                refs.append(source("MAMS annual calendar","Winter break · December and January",ALMANAC+"#page=9"))
            meaningful|=bool(refs)
        elif weekly or topic=="hours":
            entries=[]
            if t and t["first"]<=day<=t["last"] and t["days"]:
                span=", ".join(DAYS[v-1] for v in sorted(t["days"]))
                if t.get("start"):
                    span+=" from "+clock(t["start"])+(" to "+clock(t["end"]) if t.get("end") else "")+" IST"
                entries.append(span+f" on your timetable, valid through {pretty(t['last'])}.")
                refs.append(source("Your timetable",entries[-1]))
            for p in info.get("plans",[]):
                if p["kind"]=="weekly" and d["grade"] in p["grades"] and p["first"]<=day<=p["last"]:
                    entries.append(p["quote"])
                    refs.append(source("School timetable",p["quote"],p["url"]))
            if d["school_id"]=="mams-delhi" and not (t and t.get("start") and t["first"]<=day<=t["last"] and entries):
                hours="7:50 am to 2:05 pm" if d["grade"]>0 else "8:30 am to 12:30 pm"
                entries.append("MAMS usually runs from "+hours+" IST.")
                refs.append(source("MAMS published hours",entries[-1],CONTACT))
            if not entries and info.get("hours"):
                for h in info["hours"][:2]:
                    entries.append(h["quote"])
                    refs.append(source("Published timetable",h["quote"],h["url"]))
            if weekly and d["school_id"]=="mams-delhi":
                refs.append(source("MAMS annual calendar","Academic year 2026–27",ALMANAC))
            text=" ".join(dict.fromkeys(entries)) or "Add this class’s timetable in My Children."
            if weekly and not any(r["name"] in ("Your timetable","School timetable") for r in refs):
                text+=" Use Timetable & calendar to save the days this class meets."
            meaningful|=bool(refs) or weekly
        elif d["status"]=="confirmed":
            text=d["headline"]+". "+d["summary"]
            refs=[source("Reviewed notice",e["quote"],e.get("url")) for e in d.get("evidence",[])]
        else:
            summary=plan(d,info,t)
            if summary is None:
                text="No timetable is available. Add one in My Children."
            else:
                d["plan"]=summary
                meaningful=True
                text=summary["title"].rstrip(".") + (" " if summary["title"].endswith("?") else ". ") + summary["text"].strip()
                if summary["note"]:
                    if len(rows)>1:
                        text+=" "+summary["note"]
                    else:
                        notes.append(summary["note"])
                refs=summary["sources"]
        for j,ref in enumerate(refs,1):
            proof.append(dict(ref,id=f"C{i}.{j}",kind="schedule"))
            if ref.get("url"):
                links[ref["url"]]=ref["name"]
        if info.get("home") and not listing and d["status"]!="confirmed":
            links[info["home"]]=info["name"]+" · Check for updates"
        all_lines.append("- "+label+" — "+text.strip())
    if not meaningful:
        return
    caption="Next school day" if next_day else "School calendar" if holiday_list else "Regular timetable" if listing else pretty(rows[0]["date"])
    return dict(engine="public_schools",verification="schedule",mode="live",date=rows[0]["date"],
                activity=rows[0]["activity"],topic=topic,caption=caption,answer="\n".join(all_lines+notes),
                decisions=[] if listing else rows,labels=labels,proof=proof,ai_fallback=False,warning=None,
                references=[dict(url=u,name=n) for u,n in links.items()],
                follow_ups=["What is the regular timetable?","Which holidays are coming up?"])

