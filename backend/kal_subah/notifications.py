"""Owner-scoped subscriptions and a transactional change-notification outbox.

In-app events use semantic fingerprints and per-date transition sequences tied
to a subscription instance. SES delivery is
at-least-once: a crash after SES accepts mail but before the sent marker is saved
can produce a duplicate. Every email includes its stable event identifier.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .repository import ConflictError
from .service import Service, utcnow


def subscription_id(owner: str, school_id: str, grade: int, activity: str) -> str:
    return "sub-" + hashlib.sha256(f"{owner}|{school_id}|{grade}|{activity}".encode()).hexdigest()[:32]

def target_dates() -> list[str]:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    return [today.isoformat(), (today + timedelta(days=1)).isoformat()]


def _detail(result):
    parts = [result.get("headline"), result.get("attendance")]
    for key, label in (("start_time", "Starts"), ("earliest_start", "Not before"), ("latest_end", "Ends by")):
        if result.get(key):
            parts.append(f"{label} {result[key]}")
    return " / ".join(filter(None, parts))


def subscribe(service: Service, owner: str, school_id: str, grade: int, activity: str, email_enabled: bool, email: str | None, daily_enabled: bool = False) -> dict:
    if not service.store.get("SCHOOL", school_id):
        raise ValueError("School is outside supported coverage")
    if grade not in [-2, -1, *range(1, 13)] or activity not in ("regular", "exam"):
        raise ValueError("Invalid grade or activity")
    mine = [s for s in service.store.list("SUBSCRIPTION") if s["owner"] == owner]
    sid = subscription_id(owner, school_id, grade, activity)
    previous = service.store.get("SUBSCRIPTION", sid)
    if len(mine) >= 20 and not previous:
        raise ValueError("The pilot supports up to 20 subscriptions per account")
    if email_enabled and (not service.config.email_from or not email):
        raise ValueError("Email requires a configured SES sender and your verified Cognito email")
    dates = target_dates()
    baselines = {key: value for key, value in (previous or {}).get("baselines", {}).items() if key in dates}
    for target in dates:
        if target not in baselines:
            result = service.decide({"school_id": school_id, "grade": grade, "activity": activity, "date": target, "mode": "live"})
            baselines[target] = {"fingerprint": result["fingerprint"], "sequence": 0, "detail": _detail(result)}
    record = {"id": sid, "instance_id": previous.get("instance_id", uuid.uuid4().hex) if previous else uuid.uuid4().hex,
              "owner": owner, "school_id": school_id, "grade": grade, "activity": activity,
              "daily_enabled": daily_enabled, "email_enabled": email_enabled, "email": email if email_enabled else None,
              "created_at": previous.get("created_at", utcnow()) if previous else utcnow(), "baselines": baselines}
    return service.store.put("SUBSCRIPTION", sid, record, previous["version"] if previous else 0)


def evening():
    return datetime.now(ZoneInfo("Asia/Kolkata")).hour >= 18


def process_changes(service: Service) -> dict:
    dates = target_dates()
    send_digest = evening()
    created = 0
    for initial in service.store.list("SUBSCRIPTION"):
        for target in dates:
            sub = service.store.get("SUBSCRIPTION", initial["id"])
            if not sub or sub.get("instance_id") != initial.get("instance_id"):
                break
            result = service.decide({"school_id": sub["school_id"], "grade": sub["grade"], "activity": sub["activity"], "date": target, "mode": "live"})
            fingerprint = result["fingerprint"]
            baselines = {key: value for key, value in sub.get("baselines", {}).items() if key in dates}
            previous = baselines.get(target)
            # Tomorrow's baseline survives midnight and becomes today's. A new
            # future date gets its own baseline rather than a fabricated change.
            digest = bool(sub.get("daily_enabled") and target == dates[-1] and send_digest
                          and sub.get("last_digest") != target)
            changed = bool(previous and fingerprint != previous["fingerprint"])
            if digest:
                sub["last_digest"] = target
            if previous and not changed and not digest:
                continue
            sequence = previous.get("sequence", 0) + 1 if previous else 0
            detail = _detail(result)
            baselines[target] = {"fingerprint": fingerprint, "sequence": sequence, "detail": detail}
            sub["baselines"] = baselines
            writes = [("SUBSCRIPTION", sub["id"], sub, sub["version"])]
            if changed or digest:
                event_id = "change-" + hashlib.sha256(f"{sub['id']}|{sub['instance_id']}|{target}|{sequence}|{fingerprint}".encode()).hexdigest()[:32]
                notification = {"id": event_id, "at": utcnow(), "school_id": sub["school_id"], "school_name": result["school_name"], "grade": sub["grade"], "date": target, "activity": sub["activity"], "status": result["status"], "headline": result["headline"], "summary": f"Previously: {previous.get('detail') or 'Earlier details unavailable'}. Updated: {detail}. {result['summary']}", "fingerprint": fingerprint, "read": False}
                if digest and not changed:
                    notification.update(daily=True, summary=f"Evening update for {target}. {detail}. {result['summary']}")
                writes.append(("NOTIFICATION#" + sub["owner"], event_id, notification, 0))
                if sub.get("email_enabled") and sub.get("email") and service.config.email_from:
                    outbox = {"id": event_id, "subscription_id": sub["id"], "subscription_instance_id": sub["instance_id"], "owner": sub["owner"], "to": sub["email"], "status": "pending", "attempts": 0, "created_at": utcnow(), "notification": notification}
                    writes.append(("OUTBOX", event_id, outbox, 0))
            try:
                service.store.atomic(writes)
                if changed or digest:
                    created += 1
            except ConflictError:
                continue
    return {"dates": dates, "created": created}


def send_pending(service: Service) -> dict:
    if not service.config.aws or not service.config.email_from:
        return {"sent": 0, "email": "disabled"}
    import boto3
    client = boto3.client("ses", region_name=service.config.region)
    sent = 0
    for event in service.store.list("OUTBOX"):
        if event["status"] in ("sent", "cancelled", "failed"):
            continue
        now = datetime.now(timezone.utc)
        if event.get("lease_until") and datetime.fromisoformat(event["lease_until"]) > now:
            continue
        sub = service.store.get("SUBSCRIPTION", event["subscription_id"])
        if (not sub or sub.get("instance_id") != event.get("subscription_instance_id")
                or (event["notification"].get("daily") and not sub.get("daily_enabled"))
                or not sub.get("email_enabled") or sub.get("email") != event["to"]):
            event["status"] = "cancelled"
            service.store.put("OUTBOX", event["id"], event, event["version"])
            continue
        event.update(status="sending", lease_until=(now + timedelta(minutes=5)).isoformat(), attempts=event["attempts"] + 1)
        try:
            event = service.store.put("OUTBOX", event["id"], event, event["version"])
        except ConflictError:
            continue
        n = event["notification"]
        text = (f"Kal Subah — school update.\n\nSchool: {n['school_name']}\nClass: {n['grade']}\nDate: {n['date']} (Asia/Kolkata)\nActivity: {n['activity']}\nStatus: {n['status']}\n\n{n['headline']}\n{n['summary']}\n\nOpen Kal Subah for the current sources and any unresolved instructions. Check the school directly if anything is unclear.\n\nEvent: {event['id']}\nTo stop these emails, sign in to Kal Subah, open Updates, and remove the subscription or turn off email.")
        try:
            result = client.send_email(Source=service.config.email_from, Destination={"ToAddresses": [event["to"]]}, Message={"Subject": {"Data": "Kal Subah: evening update" if n.get("daily") else "Kal Subah: school instructions changed", "Charset": "UTF-8"}, "Body": {"Text": {"Data": text, "Charset": "UTF-8"}}})
            event.update(status="sent", sent_at=utcnow(), provider_message_id=result["MessageId"], lease_until=None)
            sent += 1
        except Exception as exc:
            event.update(status="failed" if event["attempts"] >= 5 else "pending", error=type(exc).__name__, lease_until=None)
        service.store.put("OUTBOX", event["id"], event, event["version"])
    return {"sent": sent}
