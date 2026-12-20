"""AWS queue and scheduled entry points. Only an opted-in post-scan template can approve an instruction automatically."""
from __future__ import annotations

import json
import logging

from .notifications import process_changes, send_pending
from .service import get_service

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def handler(event, context):
    service = get_service()
    failed = []
    for record in event.get("Records", []):
        try:
            message = json.loads(record["body"])
            service.run_job(message)
        except Exception as exc:
            logger.error("queue_job_failed message_id=%s type=%s", record.get("messageId"), type(exc).__name__)
            failed.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failed}


def schedule_handler(event, context):
    service = get_service()
    jobs = []
    for source in service.store.list("SOURCE"):
        # Registration is not approval of an automatic crawl. Explicit scheduled
        # opt-in is stored separately and only edited by a reviewer.
        if source.get("monitor_enabled", False):
            jobs.append(service.enqueue("check", {"source_id": source["id"]}))
    return {"queued": len(jobs)}


def notifications_handler(event, context):
    service = get_service()
    result = process_changes(service)
    result.update(send_pending(service))
    return result



def local_tick(service, now):
    """A local source needs explicit reviewer opt-in. Changes stay in-app."""
    from datetime import datetime
    if service.config.auth_mode != "local" or not service.config.local_monitor:
        return
    for source in service.store.list("SOURCE"):
        if not source.get("monitor_enabled"):
            continue
        try:
            last = source.get("last_checked_at")
            interval = max(15, min(60, source.get("max_age_minutes", 120) // 2))
            if last and (now - datetime.fromisoformat(last)).total_seconds() < interval * 60:
                continue
            # Check again immediately before starting in case a reviewer paused it.
            current = service.store.get("SOURCE", source["id"])
            if current and current.get("monitor_enabled") and current["version"] == source["version"]:
                service.enqueue("check", {"source_id": current["id"]})
        except Exception as exc:
            logger.warning("local_monitor_failed source=%s type=%s", source["id"], type(exc).__name__)
    process_changes(service)


def local_runner(service):
    from datetime import datetime, timezone
    from time import sleep
    from .collection import recover_local
    recover_local(service)
    while service.config.local_monitor and service.config.auth_mode == "local":
        try:
            local_tick(service, datetime.now(timezone.utc))
        except Exception as exc:
            logger.warning("local_monitor_cycle_failed type=%s", type(exc).__name__)
        sleep(60)
