"""Read class timetables and school calendars, separately from attendance orders."""
from datetime import date, timedelta
import re
from .public_review import scope, dates, VETO, DATES

DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
WEEKDAY = "(?:" + "|".join(DAYS) + ")"
HOURS = r"(?:[01]\d|2[0-3]):[0-5]\d"
CALENDAR = re.compile(r"\b(?:school|academic|holiday|annual)\s+(?:calendar|calender|almanac)|\blist of holidays\b", re.I)
HOLIDAY = re.compile(r"\b(?:holiday|school closed|winter break|summer vacation|winter vacation|christmas break)\b",re.I)
EXCLUDE = re.compile(r"\b(?:optional|tentative|restricted|homework|exam|admission|office|staff|teacher|fee|counter|bus|sports|library|special|remedial|hostel|activity|subject to|revision|correction|revised|only|ends|begins|from next)\b",re.I)
YEAR = re.compile(r"\b(20\d\d)\s*[-/–]\s*((?:20)?\d\d)\b(?![-/]\d)")
DAY_RANGE = re.compile(r"\b("+WEEKDAY+r")\s*(?:-|–|to|through)\s*("+WEEKDAY+r")\b",re.I)


def _session(text):
    years=set()
    for m in YEAR.finditer(text):
        first=int(m[1])
        if m[2] in (str(first+1),str(first+1)[-2:]):
            years.add(first)
    if len(years)==1:
        y=years.pop()
        return f"{y}-04-01",f"{y+1}-03-31"


def _periods(line):
    pairs=re.findall(r"\b("+HOURS+r")\s*(?:to|–|-)\s*("+HOURS+r")\b",line,re.I)
    if len(pairs)==1 and pairs[0][0]<pairs[0][1] and not re.search(r"\b[ap]\.?m\.?",line,re.I):
        return pairs[0]
    return None,None


def school_plans(doc):
    """Only keep explicit, scoped rows. Never turn an empty calendar cell into a class."""
    if doc.get("ocr") or doc["kind"] not in ("Calendar","Timings"):
        return []
    text=doc["text"]
    session=_session(text)
    output=[]
    def add(quote, grades, days=None, closed=None):
        if not grades or len(output)>=120 or len(quote)>270 or re.search(r"@|https?:|[0-9]{9}",quote):
            return
        if closed:
            start,end=closed
            hours=(None,None)
        else:
            if not session or not days or re.search(r"\b(?:sections?|selected|batches|groups?|online|hybrid|alternate|except|participants)\b",quote,re.I):
                return
            start,end=session
            hours=_periods(quote)
        output.append(dict(grades=grades,days=days or [],first=start,last=end,kind="closed" if closed else "weekly",
                           start=hours[0],end=hours[1],quote=quote,url=doc["url"]))
    def safe(line):
        return not (EXCLUDE.search(line) or VETO.search(line))
    def holiday(line):
        if not safe(line) or not HOLIDAY.search(line):
            return
        grades=scope(line)
        if not grades or re.search(r"\b(?:optional|instead|sections?|batches|groups?|selected|participants|only|reopens?|ends?|begins?)\b",line,re.I):
            return
        when=dates(line)
        if when:
            weekdays=[w.title() for w in re.findall(WEEKDAY,line,re.I)]
            if weekdays and weekdays!=[date.fromisoformat(d).strftime("%A") for d in when]:
                return
            for day in when:
                add(line,grades,closed=(day,day))
        else:
            spans=list(DATES.finditer(line))
            if len(spans)==2 and re.fullmatch(r"\s*(?:to|through|[-–])\s*",line[spans[0].end():spans[1].start()],re.I):
                a,b=map(lambda m:dates(m[0]),spans)
                if len(a)==len(b)==1 and timedelta()<=date.fromisoformat(b[0])-date.fromisoformat(a[0])<=timedelta(days=95):
                    add(line,grades,closed=(a[0],b[0]))
    for raw in text.splitlines():
        line=" ".join(raw.split())
        if not line or len(line)>270 or not safe(line):
            continue
        if doc["kind"]=="Calendar":
            holiday(line)
            continue
        spans=list(DAY_RANGE.finditer(line))
        if (len(spans)!=1 or not session or len(re.findall(WEEKDAY,line,re.I))!=2
            or not re.search(r"\b(?:school days|working days|regular classes|weekly timetable|school timings|class timetable)\b",line,re.I)
            or DATES.search(line) or re.search(r"\b(?:closed|online|vacation|holiday|hybrid|break|winter|summer|alternate)\b",line,re.I)):
            continue
        first,last=(DAYS.index(x.title())+1 for x in spans[0].groups())
        if first<=last:
            add(line,scope(line),list(range(first,last+1)))
    for table in doc.get("tables",[]):
        rows=table["rows"]
        title=table["section"]
        if table.get("merged") or not rows or not safe(title):
            continue
        if doc["kind"]=="Calendar":
            if not (CALENDAR.search(title) or CALENDAR.search(doc["title"])):
                continue
            for row in rows[1:]:
                holiday(title+" / "+" ".join(row))
        elif session and re.search(r"time\s*table|weekly schedule",title,re.I) and scope(title):
            if not re.fullmatch(r"(?:day|weekday|day / period)",rows[0][0] if rows[0] else "",re.I):
                continue
            for row in rows[1:]:
                if not row or len(row)!=len(rows[0]) or row[0].title() not in DAYS:
                    continue
                quote=title+" / "+" ".join(row)
                if not safe(quote) or re.search(r"\b(?:holiday|break|vacation|online|hybrid|closed|off|alternate)\b",quote,re.I):
                    continue
                if any(re.fullmatch(r"(?:english|maths?|mathematics|hindi|science|physics|history|biology|chemistry|social science|evs)",x,re.I) for x in row[1:]):
                    add(quote,scope(title),[DAYS.index(row[0].title())+1])
    return output


# Indexed entries from school almanacs whose visual grids cannot be read as plain text.
# Each entry is school-, session- and grade-specific. No general Delhi dates are imported.
MAMS="https://agrasenschool.com/"
DPS="https://dpsmathuraroad.org/pdfs/"
ALMANAC=MAMS+"pdf/academic_calendar.pdf"
MODE=MAMS+"admin/uploads/circulars/6afd73ed9b7d8_1794995181.pdf"
CONTACT=MAMS+"contact_details.php"
def indexed(sid,grade):
    if sid=="mams-delhi":
        return [("2026-12-25","2026-12-25","Christmas",ALMANAC+"#page=9"),
                ("2027-01-26","2027-01-26","Republic Day",ALMANAC+"#page=10")]
    if sid=="dps-mathura-road" and 2<=grade<=12:
        url=DPS+("Calender-JR.pdf" if grade<=5 else "2026-2027-Academic-Calendar.pdf")+"#page=2"
        items=[("2026-12-25","2026-12-25","Christmas",url)]
        if grade>=6:
            items.append(("2027-01-01","2027-01-01","Winter vacation begins",url.replace("page=2","page=1")))
        return items
    return []

