"""Durable batches for a single snapshot of an official source."""
import hashlib
from dataclasses import replace
import json
import time
from datetime import datetime, timezone

from .acquisition import FetchError
from .connectors import ListingResult, collect_listing
from .long_documents import ContinueJob, immutable
from .repository import ConflictError


def check_documents(service, source, configured, job_id, fetch, gaps):
    from .service import source_configuration, utcnow
    store = service.store
    observer=getattr(service,"scan_observer",None)
    start = time.monotonic()
    state = store.get("SCAN", job_id) if job_id else None
    signature = hashlib.sha256(configured.encode()).hexdigest()
    if state:
        if state["configuration"] != signature:
            raise ConflictError("Source configuration changed. Start a new check.")
        links = []
        for n in range(state["slices"]):
            links.extend(store.get("SCAN_PAGE", f"{job_id}-{n}")["urls"])
        report = ListingResult(document_urls=links, **state["report"])
        gaps.extend(state["gaps"])
    old_failures = 0 if not state else state.get("failed_count", 0) - len(gaps)
    if not state:
        stamp = utcnow()
        report = collect_listing(source, service.config, fetch=fetch, pipeline=True, **({"observer":observer} if observer else {}))
        links = report.document_urls
        meta = vars(report).copy()
        del meta["document_urls"]
        state = dict(configuration=signature, report=meta, cursor=0, gaps=[],
                     total=len(links), slices=(len(links)+49)//50, started=stamp)
        if job_id:
            for n in range(state["slices"]):
                immutable(store, "SCAN_PAGE", f"{job_id}-{n}", {"urls": links[n*50:n*50+50]})
            state = store.put("SCAN", job_id, state, 0)
    batch = max(1, min(20, source.get("max_discovered_documents", 20)))
    first = state["cursor"]
    for index in range(first, len(links)):
        if job_id and service.config.aws and (index-first >= batch or time.monotonic()-start > 145):
            raise ContinueJob()
        if observer and observer.stop.is_set():
            raise FetchError("Preview closed")
        current = store.get("SOURCE", source["id"])
        if not current or source_configuration(current) != configured:
            raise ConflictError("Source configuration changed. Run a fresh source check.")
        url = links[index]
        older = report.recent_count is not None and index >= report.recent_count
        ref = hashlib.sha256((signature+url).encode()).hexdigest()
        prior = store.get("ARCHIVE_INDEX", ref) if older else None
        # Old URLs keep their original retrieval time. Refresh weekly or when
        # their listing changes. Never reuse a missing or replaced original.
        reusable = False
        if prior and prior["listing"] == report.listing_sha256:
            age = datetime.now(timezone.utc)-datetime.fromisoformat(prior["retrieved"])
            saved = store.get("DOCUMENT", prior["document_id"])
            reusable = bool(saved and not saved.get("replaced_by") and 0 <= age.total_seconds() < 604800)
            if observer and reusable and saved.get("status")=="needs_ocr":
                reusable=False
        document=saved if reusable else None
        for attempt in range(0 if reusable else 3):
            try:
                document = service.ingest(source["id"], url)
                if older and document and document.get("id"):
                    store.put("ARCHIVE_INDEX",ref,dict(document_id=document["id"], listing=report.listing_sha256,
                                                       retrieved=utcnow()),prior["version"] if prior else 0)
                break
            except FetchError as exc:
                reason = str(exc)
                transient = any(token in reason for token in
                    ("HTTP 408", "HTTP 429", "HTTP 5", "timed out", "downloaded securely"))
                # Retry a published but missing file once. Do not retry a blocked host.
                missing = "HTTP 404" in reason
                if ((transient and attempt < 2) or (missing and not attempt)) and time.monotonic()-start < 180:
                    time.sleep(0.5 * 2**attempt)
                    continue
                if observer:
                    observer.failed(source["id"],url,reason,index+1)
                gaps.append({"position": index+1, "url": url[:1024], "error": reason[:160]})
                break
        if observer:
            observer.received(source["id"],url,document,index+1)
        state["reused"] = state.get("reused",0) + int(reusable)
        if job_id:
            state.update(cursor=index+1, gaps=gaps[:100], failed_count=old_failures+len(gaps))
            state = store.put("SCAN", job_id, state, state["version"])
        if not service.config.aws and (index-first+1) % batch == 0:
            start = time.monotonic()
    failed = state.get("failed_count", len(gaps))
    if gaps:
        failed_urls = {item["url"] for item in gaps}
        for gap in gaps:
            for other in report.alternate_rows.get(gap["url"], []):
                if other in links and other not in failed_urls and other.startswith("https://"):
                    gap["alternate_url"] = other
        raise FetchError(f"Checked {len(links)-failed} of {len(links)} documents successfully. "
                         f"{failed} failed. First problem: {gaps[0]['error']}. "
                         "Coverage remains incomplete. Review failed links and retry.")
    if state.get("reused"):
        report = replace(report, coverage_note=report.coverage_note +
                         f" {state['reused']} older files reused from the past seven days.")
    return report, state["started"]


def dispatch_next(config, message):
    import boto3
    boto3.client("sqs", region_name=config.region).send_message(
        QueueUrl=config.job_queue_url, MessageBody=json.dumps(message))


def recover_local(service):
    """Only resume unfinished work owned by this local SQLite installation."""
    if service.config.aws or service.config.vercel or not hasattr(service.store, "db"):
        return
    store = service.store
    with store.lock:
        rows = store.db.execute(
            "SELECT id FROM records WHERE kind='JOB' AND json_extract(payload,'$.status')='queued' "
            "AND json_extract(payload,'$.action') IN ('check','auto_extract','extract')").fetchall()
    for (job_id,) in rows:
        job = store.get("JOB", job_id)
        if not job or job["status"] != "queued":
            continue
        try:
            service.run_job(job)
        except Exception:
            import logging
            logging.getLogger(__name__).warning("resume_failed job=%s", job_id)
