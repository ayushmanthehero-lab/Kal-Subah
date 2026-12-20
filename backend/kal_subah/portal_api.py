"""Guided operator review and explicitly authorized school access."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .acquisition import canonical_url
from .models import ConfirmedTrue, School, Source
from .resolver import _source_coverage
from .school_portal import SchoolPortal, GuidedNoticeForm, UploadForm
from .security import identity
from .service import clean_record, get_service, identifier

router = APIRouter()
logger = logging.getLogger(__name__)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GuidedInput(Input):
    form: GuidedNoticeForm


class PublishInput(GuidedInput):
    expected_version: int = Field(ge=1, strict=True)
    review_note: str = Field(min_length=10, max_length=2000)
    confirm_original_viewed: ConfirmedTrue


class ReviewInput(Input):
    expected_version: int = Field(ge=1, strict=True)
    review_note: str = Field(min_length=10, max_length=2000)


class TranscribeInput(ReviewInput):
    text: str = Field(min_length=30, max_length=140000)
    confirm_original_viewed: ConfirmedTrue


class GrantInput(Input):
    role: Literal["submitter", "publisher"] = "submitter"
    active: bool = Field(default=True, strict=True)
    expected_version: int = Field(default=0, ge=0, strict=True)
    review_note: str = Field(min_length=10, max_length=2000)


class IngestInput(Input):
    source_id: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=2048)


class MonitoringInput(Input):
    expected_version: int = Field(ge=1, strict=True)
    enabled: bool = Field(strict=True)


def _local_job(service, message):
    try:
        service.run_job(message)
    except Exception as exc:
        logger.error("staff_job_failed job=%s type=%s", message["id"], type(exc).__name__)


def original_response(service, doc):
    suffix = ".pdf" if doc["content_type"] == "application/pdf" else ".txt"
    filename = doc["id"] + suffix
    if service.config.aws:
        import boto3
        url = boto3.client("s3", region_name=service.config.region).generate_presigned_url(
            "get_object", Params={"Bucket": service.config.evidence_bucket, "Key": doc["evidence_key"],
                                  "ResponseContentDisposition": f'attachment; filename="{filename}"',
                                  "ResponseContentType": "application/octet-stream"}, ExpiresIn=60)
        return {"download_url": url, "expires_in": 60}
    path = (service.config.data_dir / doc["evidence_key"]).resolve()
    if not path.is_relative_to(service.config.data_dir.resolve()) or not path.is_file():
        raise HTTPException(404, "Collected original is unavailable")
    return FileResponse(path, media_type="application/octet-stream", filename=filename)


@router.get("/api/readiness")
def readiness():
    """Coverage facts, not a claim that every class has a known timetable."""
    service = get_service()
    sources = [Source.model_validate(clean_record(s)) for s in service.store.list("SOURCE")]
    current = service.current_notices()
    rows = []
    for raw in service.store.list("SCHOOL"):
        if raw["id"] == "example-school":
            continue
        school = School.model_validate(clean_record(raw))
        coverage, checked, reasons, _ = _source_coverage(school, sources, datetime.now(timezone.utc))
        approved = [n for n in current if n["source_id"] in school.source_ids
                    and n["review_status"] == "approved" and n.get("integrity_status") == "current"
                    and (not n["school_ids"] or school.id in n["school_ids"])]
        rows.append({"id": school.id, "name": school.name,
                     "coverage_status": coverage.status,
                     "last_verified_at": checked.isoformat() if checked else None,
                     "reviewed_notice_count": len(approved),
                     "source_count": len(school.source_ids),
                     "reasons": [r.message for r in reasons],
                     "sources": [s.model_dump(mode="json") for s in coverage.sources],
                     "answer_scope": "A parent answer still requires reviewed instructions for the selected class and date."})
    return {"schools": rows, "service_scope": "Independent public-source pilot",
            "school_partnerships_claimed": False,
            "note": "Public circulars only. Private school messages are not monitored. Every answer shows its own evidence and dates."}


@router.post("/api/admin/documents/{doc_id}/preview-guided")
async def operator_preview(doc_id: str, body: GuidedInput, request: Request):
    await identity(request, reviewer=True)
    service = get_service()
    doc = service.store.get("DOCUMENT", identifier(doc_id))
    if not doc:
        raise HTTPException(404, "Unknown collected document")
    candidate = SchoolPortal(service).build_candidate(doc, body.form)
    service.validate_candidate(doc_id, candidate)
    return {"notice": candidate, "document_id": doc_id, "expected_version": doc["version"],
            "preview_label": "Draft checked against the collected text. Nothing has been published."}


@router.post("/api/admin/documents/{doc_id}/publish-guided")
async def operator_publish(doc_id: str, body: PublishInput, request: Request):
    who = await identity(request, reviewer=True)
    service = get_service()
    doc = service.store.get("DOCUMENT", identifier(doc_id))
    if not doc:
        raise HTTPException(404, "Unknown collected document")
    candidate = SchoolPortal(service).build_candidate(doc, body.form)
    notice = service.approve(doc_id, candidate, body.expected_version, body.review_note, who["sub"])
    return {"notice": notice}


@router.get("/api/staff/context")
async def context(request: Request):
    return SchoolPortal(get_service()).bootstrap(await identity(request))


@router.get("/api/staff/documents")
async def staff_documents(request: Request, school_id: str | None = None):
    return {"documents": SchoolPortal(get_service()).list_documents(await identity(request), school_id)}


@router.get("/api/staff/notices")
async def staff_notices(request: Request, school_id: str):
    return {"notices": SchoolPortal(get_service()).list_notices(await identity(request), school_id)}


@router.get("/api/staff/documents/{doc_id}/original")
async def staff_original(doc_id: str, request: Request):
    service = get_service()
    doc = SchoolPortal(service).get_document(await identity(request), doc_id)
    return original_response(service, doc)


@router.post("/api/staff/uploads")
async def staff_upload(body: UploadForm, request: Request):
    return {"document": SchoolPortal(get_service()).upload(await identity(request), body.model_dump(mode="json"))}


@router.post("/api/staff/ingest")
async def staff_ingest(body: IngestInput, request: Request, background: BackgroundTasks):
    who = await identity(request)
    service = get_service()
    portal = SchoolPortal(service)
    source = portal._source(body.source_id)
    portal._permit(who, source["school_id"])
    url = canonical_url(body.url, source["allowed_hosts"])
    # No access tokens are persisted. Current school grants are checked again
    # by the worker, after collection, and in the storage transaction.
    who_for_job = {"sub": who["sub"], "groups": ["reviewers"] if "reviewers" in who.get("groups", []) else []}
    queued = service.enqueue("staff_ingest", {"source_id": body.source_id, "url": url,
                                               "actor": who["sub"], "school_identity": who_for_job}, run_local=False)
    if not service.config.aws:
        background.add_task(_local_job, service, queued["job"])
    return queued


@router.get("/api/staff/jobs/{job_id}")
async def staff_job(job_id: str, request: Request):
    who = await identity(request)
    service = get_service()
    record = service.store.get("JOB", identifier(job_id))
    if not record or record.get("action") != "staff_ingest":
        raise HTTPException(404, "Job not found")
    source = SchoolPortal(service)._source(record["payload"]["source_id"])
    SchoolPortal(service)._permit(who, source["school_id"])
    return {"job": {k: v for k, v in record.items() if k != "payload"}}


@router.post("/api/staff/documents/{doc_id}/preview")
async def staff_preview(doc_id: str, body: GuidedInput, request: Request):
    return SchoolPortal(get_service()).preview(await identity(request), doc_id, body.form.model_dump(mode="json"))


@router.post("/api/staff/documents/{doc_id}/publish")
async def staff_publish(doc_id: str, body: PublishInput, request: Request):
    result = SchoolPortal(get_service()).approve(await identity(request), doc_id, body.form.model_dump(mode="json"),
             body.expected_version, body.review_note, body.confirm_original_viewed)
    return {"notice": result}


@router.post("/api/staff/documents/{doc_id}/reject")
async def staff_reject(doc_id: str, body: ReviewInput, request: Request):
    return {"document": SchoolPortal(get_service()).reject(await identity(request), doc_id, body.expected_version, body.review_note)}


@router.post("/api/staff/documents/{doc_id}/transcribe")
async def staff_transcribe(doc_id: str, body: TranscribeInput, request: Request):
    return {"document": SchoolPortal(get_service()).transcribe(await identity(request), doc_id, body.text,
            body.expected_version, body.review_note, body.confirm_original_viewed)}


@router.post("/api/staff/documents/{doc_id}/reopen")
async def staff_reopen(doc_id: str, body: ReviewInput, request: Request):
    return {"document": SchoolPortal(get_service()).reopen(await identity(request), doc_id, body.expected_version, body.review_note)}


@router.get("/api/admin/staff")
async def staff_grants(request: Request, school_id: str):
    who = await identity(request, reviewer=True)
    return {"grants": SchoolPortal(get_service()).list_grants(who, school_id)}


@router.post("/api/admin/sources/{source_id}/monitor")
async def monitor_source(source_id: str, body: MonitoringInput, request: Request):
    who = await identity(request, reviewer=True)
    service = get_service()
    source = service.store.get("SOURCE", identifier(source_id))
    if not source:
        raise HTTPException(404, "Unknown source")
    source["monitor_enabled"] = body.enabled
    service.store.atomic([("SOURCE", source_id, source, body.expected_version),
        service.audit("source.monitoring_changed", who["sub"], {"source_id": source_id, "enabled": body.enabled})])
    return {"source": service.store.get("SOURCE", source_id),
            "scheduler_enabled": bool((service.config.aws and service.config.schedules_enabled) or (service.config.auth_mode == "local" and service.config.local_monitor))}


@router.put("/api/admin/staff/{school_id}/{account_id}")
async def staff_grant(school_id: str, account_id: str, body: GrantInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"grant": SchoolPortal(get_service()).save_grant(who, school_id, account_id, body.role,
            body.active, body.expected_version, body.review_note)}
