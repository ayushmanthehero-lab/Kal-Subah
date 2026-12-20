"""HTTP API, local static server, and AWS Lambda adapter."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import __version__
from .notifications import subscribe
from .models import ConfirmedTrue
from .repository import ConflictError
from .security import identity, verified_email
from .service import clean_record, get_service, identifier
from .school_portal import PortalAccessError
from .settings import settings

logger = logging.getLogger(__name__)
_DEPLOYED = settings.aws or settings.vercel
app = FastAPI(
    title="Kal Subah",
    version=__version__,
    description="Evidence-backed school instructions. Live data and historical replay remain separate.",
    docs_url=None if _DEPLOYED else "/api/docs",
    openapi_url=None if _DEPLOYED else "/api/openapi.json",
    redoc_url=None,
)
if settings.cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "X-Local-Admin"])
if not _DEPLOYED:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])


def _build_csp() -> str:
    connect = ["'self'"]
    if settings.cognito_domain:
        parsed = urlparse(settings.cognito_domain)
        if parsed.scheme == "https" and parsed.netloc:
            connect.append(f"https://{parsed.netloc}")
    frame = "'none'" if _DEPLOYED else "'self'"
    return (
        f"default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors {frame}; "
        "script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
        f"connect-src {' '.join(connect)}; form-action 'self'"
    )


_CSP_HEADER = _build_csp()

# Bounded in-memory sliding-window rate limiter for POST /api/ask (protects Bedrock spend).
_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, deque[float]] = {}
_MAX_TRACKED_CLIENTS = 2048


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _client_key(request: Request) -> str:
    if settings.aws:
        source = request.scope.get("aws.event", {}).get("requestContext", {}).get("http", {}).get("sourceIp")
        return (source or (request.client.host if request.client else "unknown"))[:64]
    if _DEPLOYED:
        for header in ("x-vercel-forwarded-for", "x-forwarded-for", "x-real-ip"):
            val = request.headers.get(header, "")
            if val:
                ip = val.split(",")[0].strip()
                if ip:
                    return ip[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _check_ask_origin(request: Request) -> None:
    if not _DEPLOYED:
        return
    origin = request.headers.get("origin", "").strip()
    if not origin:
        return
    parsed = urlparse(origin)
    host = request.headers.get("host", "").strip().lower()
    allowed = {o.lower() for o in settings.cors_origins}
    if parsed.netloc.lower() != host and origin.rstrip("/").lower() not in allowed:
        raise HTTPException(403, "Cross-origin AI requests are not permitted.")


def _enforce_ask_rate_limit(request: Request) -> None:
    per_min = _int_env("ASK_RATE_LIMIT_PER_MIN", 12)
    per_hour = _int_env("ASK_RATE_LIMIT_PER_HOUR", 80)
    if per_min == 0 and per_hour == 0:
        return
    now = time.monotonic()
    key = _client_key(request)
    with _RATE_LOCK:
        if len(_RATE_BUCKETS) >= _MAX_TRACKED_CLIENTS and key not in _RATE_BUCKETS:
            cutoff = now - 3600.0
            stale = [k for k, dq in _RATE_BUCKETS.items() if not dq or dq[-1] < cutoff]
            for k in stale:
                del _RATE_BUCKETS[k]
            if len(_RATE_BUCKETS) >= _MAX_TRACKED_CLIENTS:
                _RATE_BUCKETS.pop(next(iter(_RATE_BUCKETS)))
        dq = _RATE_BUCKETS.setdefault(key, deque())
        while dq and now - dq[0] > 3600.0:
            dq.popleft()
        if per_hour and len(dq) >= per_hour:
            retry = max(1, int(3600.0 - (now - dq[0])))
            raise HTTPException(429, "Too many questions from this network right now. Please try again later.", headers={"Retry-After": str(retry)})
        if per_min:
            recent = sum(1 for ts in dq if now - ts <= 60.0)
            if recent >= per_min:
                raise HTTPException(429, "You're asking very quickly — please wait a moment and try again.", headers={"Retry-After": "30"})
        dq.append(now)


@app.middleware("http")
async def headers_and_limits(request: Request, call_next):
    limit = 2_900_000 if request.url.path == "/api/staff/uploads" else 300_000
    length = request.headers.get("content-length")
    if length and (not length.isdigit() or int(length) > limit):
        return JSONResponse({"detail": "Request exceeds this endpoint's size limit"}, status_code=413)
    # API Gateway also bounds bodies; cap chunked requests locally before parsers.
    if request.method in ("POST", "PUT", "PATCH"):
        body = await request.body()
        if len(body) > limit:
            return JSONResponse({"detail": "Request exceeds this endpoint's size limit"}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY" if _DEPLOYED else "SAMEORIGIN"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
    if _DEPLOYED:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    elif not _DEPLOYED:
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(ConflictError)
async def conflict_handler(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(PortalAccessError)
async def portal_access_handler(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=403)


@app.exception_handler(ValueError)
async def value_handler(request, exc):
    if isinstance(exc, ValidationError):
        return JSONResponse({"detail": jsonable_encoder(exc.errors(include_url=False, include_context=False))}, status_code=422)
    return JSONResponse({"detail": str(exc)}, status_code=400)


@app.exception_handler(RuntimeError)
async def runtime_handler(request, exc):
    if _DEPLOYED:
        logger.error("runtime_error path=%s type=%s", request.url.path, type(exc).__name__)
        return JSONResponse({"detail": "This service is temporarily unavailable. Please try again shortly."}, status_code=503)
    from .bedrock_ai import scrub_sensitive
    return JSONResponse({"detail": scrub_sensitive(str(exc))}, status_code=503)


@app.exception_handler(Exception)
async def error_handler(request, exc):
    logger.error("request_failed path=%s type=%s", request.url.path, type(exc).__name__)
    return JSONResponse({"detail": "This operation could not be completed. No school instruction was inferred. Check service logs and retry."}, status_code=503)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


from .schedules import Timetable, attach


class DecisionInput(Input):
    timetable: Timetable | None = None
    school_id: str = Field(min_length=1, max_length=100)
    grade: int = Field(ge=-2, le=12, strict=True)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    activity: Literal["regular", "exam"] = "regular"
    mode: Literal["live", "replay"] = "live"
    scenario_id: str | None = None
    known_as_of: str | None = None


class CompareInput(Input):
    requests: list[DecisionInput] = Field(min_length=1, max_length=6)


class AskProfile(Input):
    timetable: Timetable | None = None
    alias: str = Field(default="Child", min_length=1, max_length=32)
    school_id: str = Field(min_length=1, max_length=100)
    grade: int = Field(ge=-2, le=12, strict=True)


class AskInput(Input):
    question: str = Field(min_length=1, max_length=400)
    profiles: list[AskProfile] = Field(default_factory=list, max_length=6)
    mode: Literal["live", "replay"] | None = None
    scenario_id: str | None = Field(default=None, max_length=100)
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    activity: Literal["regular", "exam"] = "regular"


class IngestInput(Input):
    source_id: str
    url: str = Field(max_length=2048)


class ReviewInput(Input):
    expected_version: int = Field(ge=1, strict=True)
    review_note: str = Field(min_length=10, max_length=2000)


class ApprovalInput(ReviewInput):
    notice: dict


class TranscriptionInput(ReviewInput):
    text: str = Field(min_length=30, max_length=140_000)
    confirm_original_viewed: ConfirmedTrue


class SourceInput(Input):
    source: dict
    expected_version: int = Field(default=0, ge=0, strict=True)

class SchoolInput(Input):
    school: dict
    expected_version: int = Field(default=0, ge=0, strict=True)


class SubscriptionInput(Input):
    school_id: str
    grade: int = Field(ge=-2, le=12, strict=True)
    activity: Literal["regular", "exam"] = "regular"
    email_enabled: bool = False
    daily_enabled: bool = False


@app.get("/api/winter")
def winter_weather():
    if not getattr(get_service(),"judge_demo",False):
        raise HTTPException(404,"Unavailable")
    from .winter import winter_records,diagnostics
    rows=winter_records()
    return {"source":"Amazon S3 / NOAA","records":rows,"status":"available" if rows else "unavailable","issues":[] if rows else diagnostics}


@app.get("/api/health")
def health():
    if _DEPLOYED:
        return {"status": "ok"}
    return {"status": "ok", "mode": settings.auth_mode, "version": __version__, "storage": settings.store_backend}


@app.get("/api/config")
def config():
    from .bedrock_ai import bedrock_auth_mode, effective_model_id
    model_id = effective_model_id(settings)
    features: dict[str, Any] = {
        "email": bool(settings.aws and settings.email_from),
        "bedrock": bool(model_id),
        "ocr": settings.aws,
        "auto_draft": settings.auto_draft and bool(model_id),
        "scheduled_checks": bool((settings.aws and settings.schedules_enabled) or (settings.auth_mode == "local" and settings.local_monitor)),
    }
    if settings.auth_mode == "local" or (settings.auth_mode=="public" and getattr(get_service(),"judge_demo",False)):
        features["judge_demo"]=settings.auth_mode=="public"
        features["multi_school"] = hasattr(get_service(),"network")
        if features["multi_school"]:
            network=get_service().network
            features["auto_ergo"]=network.feed.use_ergo
            features["campus_grades"]={sid:{"min":site.get("minimum",-2),"max":site.get("maximum",12),
                "choices":[network.sites[k]["school"]["name"] for k in site.get("alternatives",[]) if k in network.sites]}
                for sid,site in network.sites.items()}
        features["preview_feed"] = hasattr(get_service(),"preview_feed")
        features["bedrock_model"] = model_id or None
        features["bedrock_auth_mode"] = bedrock_auth_mode(settings)
        if features["judge_demo"]:
            from .aws_bridge import features as cloud_features
            features.update(cloud_features())
    result: dict[str, Any] = {
        "auth_mode": settings.auth_mode,
        "cognito_domain": settings.cognito_domain if settings.auth_mode == "cognito" else "",
        "client_id": settings.cognito_client_id if settings.auth_mode == "cognito" else "",
        "region": settings.region if settings.auth_mode != "public" else "",
        "features": features,
    }
    if settings.auth_mode == "local":
        result["local_admin_token"] = settings.local_admin_token
    return result


@app.get("/api/preview-feed")
def preview_feed():
    feed=getattr(get_service(),"preview_feed",None) if settings.auth_mode=="local" else None
    if not feed:
        raise HTTPException(404,"Preview feed unavailable")
    return feed.snapshot()


@app.post("/api/public-updates")
def public_updates(body: CompareInput):
    network=getattr(get_service(),"network",None) if settings.auth_mode=="local" or getattr(get_service(),"judge_demo",False) else None
    if not network:
        raise HTTPException(404,"School preview unavailable")
    updates=[]
    for req in body.requests:
        if req.mode!="live" or req.school_id not in {*network.sites,"mams-delhi"}:
            updates.append(None)
            continue
        network.watch(req.school_id,req.grade)
        updates.append(network.snapshot(req.school_id,req.grade))
    if getattr(get_service(),"judge_demo",False):
        from .aws_bridge import status
        cloud=status()
        if cloud:
            return {"updates":updates,"document_calls_used":cloud["used"]["documents"],
                    "document_call_limit":cloud["limits"]["documents"]}
    return {"updates":updates,"document_calls_used":network.feed.limit-network.feed.remaining,
            "document_call_limit":network.feed.limit}


@app.get("/api/schools")
def schools():
    service=get_service()
    items=service.store.list("SCHOOL")
    if getattr(service,"judge_demo",False):
        items=[i for i in items if i["id"]!="example-school"]
    return {"schools":items}


@app.get("/api/sources")
def sources():
    records = get_service().store.list("SOURCE")
    private = {"coverage_reviewed_by", "collection_gaps"}
    return {"sources": [{k: v for k, v in s.items() if k not in private} for s in records]}


@app.get("/api/scenarios")
def scenarios():
    from .fixtures import get_scenarios
    return {"scenarios": get_scenarios()}


@app.get("/api/notices")
def notices(mode: Literal["live", "replay"] = "live", scenario_id: str | None = None):
    if mode == "replay":
        from .fixtures import get_replay_bundle
        if not scenario_id:
            raise HTTPException(400, "Choose a historical scenario")
        try:
            bundle = get_replay_bundle(scenario_id)
        except KeyError as exc:
            raise HTTPException(404, "Unknown historical scenario") from exc
        cutoff = datetime.fromisoformat(bundle["known_as_of"].replace("Z", "+00:00"))
        visible = [n for n in bundle["notices"]
                   if all(not n.get(key) or datetime.fromisoformat(n[key].replace("Z", "+00:00")) <= cutoff
                          for key in ("issued_at", "observed_at", "reviewed_at"))]
        return {"notices": visible}
    return {"notices": [n for n in get_service().current_notices() if n["review_status"] == "approved"]}


@app.post("/api/decisions")
def decisions(body: DecisionInput):
    if getattr(get_service(),"judge_demo",False) and body.mode!="live":
        raise HTTPException(404,"Unavailable")
    result=get_service().decide(body.model_dump(exclude_none=True,exclude={"timetable"}))
    if getattr(get_service(),"judge_demo",False):
        from .winter import release
        result=release(result)
    if body.mode=="live":
        attach(result,getattr(get_service(),"network",None),body.timetable.model_dump() if body.timetable else None,True)
    return result


@app.post("/api/compare")
def compare(body: CompareInput):
    service=get_service()
    if getattr(service,"judge_demo",False) and any(r.mode!="live" for r in body.requests):
        raise HTTPException(404,"Unavailable")
    if getattr(service,"judge_demo",False) and hasattr(service.network,"prepare"):
        service.network.prepare([dict(school_id=r.school_id,grade=r.grade) for r in body.requests])
    results=[service.decide(r.model_dump(exclude_none=True,exclude={"timetable"})) for r in body.requests]
    if getattr(service,"judge_demo",False):
        from .winter import release
        results=[release(d) for d in results]
    feed=getattr(service,"preview_feed",None)
    if feed:
        from .class_review import select
        rows=feed.current()
        for req,d in zip(body.requests,results):
            if req.mode=="live" and hasattr(service,"network"):
                service.network.watch(d["school_id"],d["grade"])
            if req.mode=="live" and d["school_id"]=="mams-delhi":
                d["bulletins"]=select(rows,d["grade"],d["date"],d["activity"])
    for req,d in zip(body.requests,results):
        if req.mode=="live":
            attach(d,getattr(service,"network",None),req.timetable.model_dump() if req.timetable else None,True)
    return {"decisions":results}


class FamilyMessage(Input):
    message: str = Field(min_length=1, max_length=400)


@app.post("/api/family/preview")
def preview_family(body: FamilyMessage, request: Request):
    _check_ask_origin(request)
    _enforce_ask_rate_limit(request)
    from .family_setup import family_preview
    return family_preview(get_service(), body.message)


@app.post("/api/ask")
def ask(body: AskInput, request: Request):
    _check_ask_origin(request)
    _enforce_ask_rate_limit(request)
    from .bedrock_ai import answer_parent_question
    if getattr(get_service(),"judge_demo",False) and (body.mode=="replay" or body.scenario_id):
        raise HTTPException(404,"Unavailable")
    payload=body.model_dump(exclude_none=True)
    if getattr(get_service(),"judge_demo",False):
        from .aws_bridge import answer
        return answer(get_service(),payload,answer_parent_question)
    return answer_parent_question(get_service(),payload)


@app.get("/api/admin/documents")
async def documents(request: Request):
    await identity(request, reviewer=True)
    service = get_service()
    dependencies = {n["document_id"]: n["note"] for n in service.current_notices()
                    if n["review_status"] == "pending"}
    records = service.store.list("DOCUMENT")
    reports = {r["id"]:r for r in service.store.list("AUTO_REVIEW")} if hasattr(service,"preview_feed") else {}
    for doc in records:
        report=reports.get(doc["id"])
        if (report and report.get("sha")==doc.get("sha256") and not doc.get("replaced_by")
                and not doc.get("transcription_actor") and doc["status"]=="pending"):
            doc["automatic_review"]={"reason":report.get("reason"),"draft":report.get("draft",[])}
        if doc["id"] in dependencies:
            doc["dependency_review_required"] = True
            doc["error"] = dependencies[doc["id"]]
    return {"documents": sorted(records, key=lambda d: d["created_at"], reverse=True)}

def _background_job(service, job):
    try:
        service.run_job(job)
    except Exception as exc:
        logger.error("local_job_failed job=%s type=%s", job["id"], type(exc).__name__)


def _enqueue(service, action: str, payload: dict, background: BackgroundTasks):
    queued = service.enqueue(action, payload, run_local=False)
    if not service.config.aws:
        background.add_task(_background_job, service, queued["job"])
    return queued


@app.get("/api/admin/documents/{doc_id}/text/{section}")
async def read_part(doc_id: str, section: int, request: Request):
    await identity(request, reviewer=True)
    from .long_documents import text_part
    store = get_service().store
    doc = store.get("DOCUMENT", identifier(doc_id))
    if not doc or not 0 <= section < doc.get("text_parts", 0):
        raise HTTPException(404, "Unknown section")
    return {"text": text_part(store, doc, section), "hash": doc["text_hash"]}


@app.get("/api/admin/documents/{doc_id}/original")
async def original(doc_id: str, request: Request):
    await identity(request, reviewer=True)
    service = get_service()
    doc = service.store.get("DOCUMENT", identifier(doc_id))
    if not doc:
        raise HTTPException(404, "Unknown document")
    suffix = ".pdf" if doc["content_type"] == "application/pdf" else ".txt"
    filename = doc["id"] + suffix
    if service.config.aws:
        import boto3
        # Direct, short-lived private-object access avoids Lambda's smaller
        # synchronous response limit after binary/base64 expansion.
        url = boto3.client("s3", region_name=service.config.region).generate_presigned_url(
            "get_object", Params={"Bucket": service.config.evidence_bucket, "Key": doc["evidence_key"],
                                  "ResponseContentDisposition": f'attachment; filename="{filename}"',
                                  "ResponseContentType": "application/octet-stream"}, ExpiresIn=60)
        return {"download_url": url, "expires_in": 60}
    path = (service.config.data_dir / doc["evidence_key"]).resolve()
    if not path.is_relative_to(service.config.data_dir.resolve()) or not path.is_file():
        raise HTTPException(404, "Collected original is unavailable")
    return FileResponse(path, media_type="application/octet-stream", filename=filename)


@app.post("/api/admin/ingest")
async def ingest(body: IngestInput, request: Request, background: BackgroundTasks):
    who = await identity(request, reviewer=True)
    service = get_service()
    source = service.store.get("SOURCE", body.source_id)
    if not source:
        raise HTTPException(404, "Unknown source")
    from .acquisition import canonical_url
    url = canonical_url(body.url, source["allowed_hosts"])
    return _enqueue(service, "ingest", {"source_id": body.source_id, "url": url, "actor": who["sub"]}, background)


@app.get("/api/admin/jobs/{job_id}")
async def job(job_id: str, request: Request):
    await identity(request, reviewer=True)
    record = get_service().store.get("JOB", identifier(job_id))
    if not record:
        raise HTTPException(404, "Unknown job")
    if record.get("action") == "check":
        state = get_service().store.get("SCAN", job_id)
        if state:
            record["progress"] = f"{state['cursor']} / {state['total']} checked, {state.get('failed_count', 0)} unresolved"
    return {"job": record}


@app.post("/api/admin/documents/{doc_id}/extract")
async def extract(doc_id: str, request: Request, background: BackgroundTasks):
    who = await identity(request, reviewer=True)
    service = get_service()
    from .bedrock_ai import effective_model_id
    if not effective_model_id(service.config):
        raise HTTPException(400, "Bedrock is not configured. Set BEDROCK_MODEL_ID or AWS_BEARER_TOKEN_BEDROCK, or use the manual review editor.")
    return _enqueue(service, "extract", {"document_id": identifier(doc_id), "actor": who["sub"]}, background)


@app.post("/api/admin/documents/{doc_id}/approve")
async def approve(doc_id: str, body: ApprovalInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"notice": get_service().approve(identifier(doc_id), body.notice, body.expected_version, body.review_note, who["sub"])}


@app.post("/api/admin/documents/{doc_id}/reject")
async def reject(doc_id: str, body: ReviewInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"document": get_service().reject(identifier(doc_id), body.expected_version, body.review_note, who["sub"])}

@app.post("/api/admin/documents/{doc_id}/reopen")
async def reopen(doc_id: str, body: ReviewInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"document": get_service().reopen(identifier(doc_id), body.expected_version, body.review_note, who["sub"])}


@app.post("/api/admin/documents/{doc_id}/transcribe")
async def transcribe(doc_id: str, body: TranscriptionInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"document": get_service().transcribe(identifier(doc_id), body.text, body.expected_version, body.review_note, who["sub"])}


@app.get("/api/admin/sources")
async def admin_sources(request: Request):
    await identity(request, reviewer=True)
    return {"sources": get_service().store.list("SOURCE")}

@app.put("/api/admin/schools/{school_id}")
async def save_school(school_id: str, body: SchoolInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"school": get_service().save_school(identifier(school_id), body.school, body.expected_version, who["sub"])}


@app.put("/api/admin/sources/{source_id}")
async def save_source(source_id: str, body: SourceInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"source": get_service().save_source(identifier(source_id), body.source, body.expected_version, who["sub"])}


@app.post("/api/admin/sources/{source_id}/check")
async def check_source(source_id: str, request: Request, background: BackgroundTasks):
    await identity(request, reviewer=True)
    return _enqueue(get_service(), "check", {"source_id": identifier(source_id)}, background)


@app.post("/api/admin/sources/{source_id}/acknowledge")
async def acknowledge(source_id: str, body: ReviewInput, request: Request):
    who = await identity(request, reviewer=True)
    return {"source": get_service().acknowledge_coverage(identifier(source_id), body.expected_version, body.review_note, who["sub"])}


@app.get("/api/admin/audit")
async def audit(request: Request):
    await identity(request, reviewer=True)
    return {"events": sorted(get_service().store.list("AUDIT"), key=lambda d: d["at"], reverse=True)}


@app.get("/api/me/subscriptions")
async def my_subscriptions(request: Request):
    who = await identity(request)
    return {"subscriptions": [{k: v for k, v in s.items() if k not in ("owner", "email")} for s in get_service().store.list("SUBSCRIPTION") if s["owner"] == who["sub"]]}


@app.post("/api/me/subscriptions")
async def save_subscription(body: SubscriptionInput, request: Request):
    who = await identity(request)
    email = verified_email(who) if body.email_enabled else None
    result = subscribe(get_service(), who["sub"], body.school_id, body.grade, body.activity, body.email_enabled, email, body.daily_enabled)
    return {"subscription": {k: v for k, v in result.items() if k not in ("owner", "email")}}


@app.delete("/api/me/subscriptions/{sub_id}")
async def delete_subscription(sub_id: str, request: Request):
    who = await identity(request)
    store = get_service().store
    record = store.get("SUBSCRIPTION", identifier(sub_id))
    if not record or record["owner"] != who["sub"]:
        raise HTTPException(404, "Subscription not found")
    store.delete("SUBSCRIPTION", sub_id, record["version"])
    return {"deleted": True}


@app.get("/api/me/notifications")
async def my_notifications(request: Request):
    who = await identity(request)
    records = get_service().store.list("NOTIFICATION#" + who["sub"])
    return {"notifications": sorted(records, key=lambda n: n["at"], reverse=True)}


from .portal_api import router as portal_router
app.include_router(portal_router)

# Static frontend stays dependency-free. AWS uses its private S3/CloudFront
# deployment; Lambda packages contain the backend only.
frontend = Path(__file__).resolve().parents[2] / "frontend"
if not settings.aws and frontend.is_dir():
    app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")

try:
    from mangum import Mangum
    handler = Mangum(app, lifespan="off")
except ImportError:
    if settings.aws:
        raise
    handler = None
