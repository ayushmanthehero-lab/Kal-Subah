"""Narrow machine review. No language model or uploaded document can authorize publication."""
import os
import re
from datetime import datetime, timedelta, timezone
from .repository import ConflictError

IST = timezone(timedelta(hours=5, minutes=30))
LEAVE = re.compile(
    r"\[Page 1\] MAHARAJA AGRASEN MODEL SCHOOL \[Sr\. Secondary\] CD-BLOCK, PITAMPURA, DELHI- 110034 "
    r"Circular No\. (MAMS/(\d{4})-(\d{2})/\d{1,5}) ([A-Za-z]+ \d{1,2}, \d{4}) Dear Parents "
    r"(This is to inform you that Grades X and XII will have a study leave on ([A-Za-z]+ \d{1,2}, \d{4}) "
    r"in view of the upcoming pre-board (?:I|II) examination\.) "
    r"Kindly ensure that your ward utilise the day well to prepare for the Examination\. "
    r"Thank you for your cooperation\. Warm regards HOS"
)


def study_leave(doc, today):
    if (doc.get("origin") != "official_website" or doc.get("text_provenance") != "embedded_document_text"
            or doc.get("page_count") != 1 or doc.get("content_type") != "application/pdf"
            or doc.get("source_id") != "mams-circulars" or doc.get("status") != "pending"
            or doc.get("replaced_by") or doc.get("reviewed_at") or doc.get("transcription_actor")
            or not re.fullmatch(r"https://agrasenschool\.com/(?:admin/uploads|upload)/circulars/[\w-]+\.pdf", doc["url"])):
        return
    match = LEAVE.fullmatch(" ".join((doc.get("text") or "").split()))
    if not match:
        return
    reference, year, end, issue, quote, target = match.groups()
    issued, day = [datetime.strptime(s, "%B %d, %Y").date() for s in (issue, target)]
    if not (today - timedelta(days=7) <= issued <= today <= day <= issued + timedelta(days=14)
            and int(year) == issued.year - (issued.month < 4) and int(end) == (int(year)+1)%100):
        return
    evidence = [dict(source_id=doc["source_id"], document_id=doc["id"], url=doc["url"], page=1, quote=quote)]
    return dict(id="mams-leave-"+doc["sha256"][:24], source_id=doc["source_id"], document_id=doc["id"],
                reference=reference, title="Study leave for Classes 10 and 12 (automatic wording check)",
                issued_at=issue_date(issued), effective_from=str(day), effective_to=str(day),
                school_ids=["mams-delhi"], district="Delhi", state="Delhi", evidence=evidence,
                rules=[dict(id="study-leave", field="attendance", value="closed", grades=[10,12],
                            activities=["regular"], evidence=evidence)])


def issue_date(day):
    return str(day)+"T00:00:00+05:30"


def after_scan(service, source_id, new_links):
    if source_id != "mams-circulars" or os.getenv("AUTO_MAMS_LEAVE") != "true" or not new_links:
        return
    source = service.store.get("SOURCE", source_id)
    if (not source.get("monitor_enabled") or source.get("coverage_review_required", True)
            or source.get("collection_gaps") or source.get("connector_type") != "mams"
            or source.get("school_id") != "mams-delhi" or source.get("kind") != "school"
            or source.get("url") != "https://agrasenschool.com/e_circular.php"):
        return
    docs = service.store.list("DOCUMENT")
    pending = [d for d in docs if d["source_id"] == source_id and not d.get("replaced_by")
               and d["status"] not in ("approved","rejected")]
    if len(pending) != 1 or len(docs) >= 1000:
        return
    doc = pending[0]
    if doc["url"] not in new_links or any(d.get("replaced_by")==doc["id"] for d in docs):
        return
    try:
        notice = study_leave(doc, datetime.now(IST).date())
        if not notice:
            return
        # A dated overlap, even a possible exception, needs a person.
        day = notice["effective_from"]
        notices = service.store.list("NOTICE")
        if len(notices) >= 1000 or any(n.get("notice_type") != "routine" and
            n["effective_from"] <= day <= (n.get("effective_to") or "9999-12-31") for n in notices):
            return
        service.approve(doc["id"], notice, doc["version"], "Exact MAMS study leave template v1. Regular classes only.",
                        "machine:mams-leave-v1", required_source_version=source["version"])
    except (ValueError, ConflictError):
        return  # Leave pending for the ordinary reviewer.
