"""Concurrency and delivery checks; cloud calls are explicit SDK stubs."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import json

import boto3
from botocore.stub import Stubber
import pytest

from kal_subah.notifications import process_changes, send_pending, subscribe
from kal_subah.repository import ConflictError, DynamoStore, SQLiteStore
from kal_subah.service import Service
from kal_subah.settings import Settings


def test_only_one_concurrent_reviewer_can_update(tmp_path):
    store = SQLiteStore(tmp_path / "race.sqlite3")
    original = store.put("DOCUMENT", "doc-1", {"id": "doc-1", "status": "pending"}, 0)
    def review(actor):
        try:
            store.put("DOCUMENT", "doc-1", {"id": "doc-1", "status": "approved", "actor": actor}, original["version"])
            return True
        except ConflictError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(review, range(8)))
    assert results.count(True) == 1
    assert store.get("DOCUMENT", "doc-1")["version"] == 2
    store.db.close()


def test_stale_transaction_rolls_back_all_writes(tmp_path):
    store = SQLiteStore(tmp_path / "atomic.sqlite3")
    store.put("DOCUMENT", "d", {"id": "d"}, 0)
    with pytest.raises(ConflictError):
        store.atomic([("NOTICE", "n", {"id": "n"}, 0), ("DOCUMENT", "d", {"id": "d"}, 0)])
    assert store.get("NOTICE", "n") is None
    assert store.get("DOCUMENT", "d")["version"] == 1
    store.db.close()


def test_missing_expected_version_is_create_only():
    store = SQLiteStore(":memory:")
    store.put("X", "a", {"id": "a"})
    with pytest.raises(ConflictError):
        store.put("X", "a", {"id": "a", "new": True})


def test_pilot_limit_fails_instead_of_silently_truncating():
    store = SQLiteStore(":memory:")
    for i in range(3):
        store.put("X", str(i), {"id": str(i)}, 0)
    with pytest.raises(RuntimeError, match="limit"):
        store.list("X", limit=2)


def test_utf8_storage_limit_applies_before_commit():
    store = SQLiteStore(":memory:")
    with pytest.raises(ValueError, match="too large"):
        store.put("X", "huge", {"id": "huge", "text": "आ" * 120_000}, 0)
    assert store.get("X", "huge") is None


def dynamo():
    store = DynamoStore.__new__(DynamoStore)
    store.table_name = "test-table"
    store.client = boto3.client("dynamodb", region_name="ap-south-1", aws_access_key_id="testing", aws_secret_access_key="testing")
    return store


def item(identifier):
    return {"pk": {"S": "NOTICE"}, "sk": {"S": identifier}, "version": {"N": "1"}, "payload": {"S": json.dumps({"id": identifier})}}


def test_dynamodb_queries_every_page_consistently():
    store = dynamo()
    with Stubber(store.client) as stub:
        args = {"TableName": "test-table", "KeyConditionExpression": "pk = :kind", "ExpressionAttributeValues": {":kind": {"S": "NOTICE"}}, "ConsistentRead": True}
        key = {"pk": {"S": "NOTICE"}, "sk": {"S": "a"}}
        stub.add_response("query", {"Items": [item("a")], "LastEvaluatedKey": key}, args)
        stub.add_response("query", {"Items": [item("b")]}, {**args, "ExclusiveStartKey": key})
        assert [x["id"] for x in store.list("NOTICE")] == ["a", "b"]
        stub.assert_no_pending_responses()


def test_dynamodb_conditional_transaction_maps_conflict():
    store = dynamo()
    with Stubber(store.client) as stub:
        stub.add_client_error("transact_write_items", service_error_code="TransactionCanceledException", service_message="Conflict", modeled_fields={"CancellationReasons": [{"Code": "ConditionalCheckFailed", "Message": "changed"}]})
        with pytest.raises(ConflictError):
            store.put("NOTICE", "a", {"id": "a"}, 1)


@pytest.fixture
def monitored(tmp_path, monkeypatch):
    config = Settings(aws=False, data_dir=tmp_path, email_from="")
    service = Service(SQLiteStore(tmp_path / "notify.sqlite3"), config)
    service.store.put("SCHOOL", "school", {"id": "school"}, 0)
    current = {"fingerprint": "A", "school_name": "Example school", "status": "confirmed", "headline": "Online classes", "summary": "A reviewed test result."}
    tomorrow = (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)).isoformat()
    monkeypatch.setattr(service, "decide", lambda req: dict(current) if req["date"] == tomorrow else {**current, "fingerprint": "today-unchanged"})
    return service, current


def test_subscription_and_change_event_are_deduplicated(monitored):
    service, current = monitored
    first = subscribe(service, "parent-1", "school", 4, "regular", False, None)
    second = subscribe(service, "parent-1", "school", 4, "regular", False, None)
    assert first["id"] == second["id"]
    assert process_changes(service)["created"] == 0
    assert process_changes(service)["created"] == 0
    current["fingerprint"] = "B"
    assert process_changes(service)["created"] == 1
    assert process_changes(service)["created"] == 0
    assert len(service.store.list("NOTIFICATION#parent-1")) == 1
    assert service.store.list("NOTIFICATION#parent-2") == []
    assert service.store.list("OUTBOX") == []


def test_new_calendar_day_establishes_baseline_without_fake_change(monitored):
    service, current = monitored
    sub = subscribe(service, "parent", "school", 4, "regular", False, None)
    sub.update(baselines={"2020-01-01": {"fingerprint": "old", "sequence": 0}})
    service.store.put("SUBSCRIPTION", sub["id"], sub, sub["version"])
    assert process_changes(service)["created"] == 0
    assert service.store.list("NOTIFICATION#parent") == []


def test_repeated_transition_after_reopening_is_not_suppressed(monitored):
    service, current = monitored
    subscribe(service, "parent", "school", 4, "regular", False, None)
    for fingerprint in ("B", "A", "B"):
        current["fingerprint"] = fingerprint
        assert process_changes(service)["created"] == 1
    assert len(service.store.list("NOTIFICATION#parent")) == 3


def test_midnight_preserves_previous_tomorrow_baseline(monitored, monkeypatch):
    service, current = monitored
    old_today = "2026-01-07"
    old_tomorrow = "2026-01-08"
    monkeypatch.setattr("kal_subah.notifications.target_dates", lambda: [old_today, old_tomorrow])
    monkeypatch.setattr(service, "decide", lambda req: dict(current))
    subscribe(service, "parent", "school", 4, "regular", False, None)
    # It is now 06:00 on Jan 8; Jan 8's answer changed after the evening baseline.
    monkeypatch.setattr("kal_subah.notifications.target_dates", lambda: [old_tomorrow, "2026-01-09"])
    current["fingerprint"] = "morning-correction"
    assert process_changes(service)["created"] == 1
    assert service.store.list("NOTIFICATION#parent")[0]["date"] == old_tomorrow


def test_notification_and_email_outbox_commit_together(monitored):
    service, current = monitored
    service.config.email_from = "school@example.org"
    subscribe(service, "parent", "school", 4, "regular", True, "verified@example.org")
    process_changes(service)
    current["fingerprint"] = "new"
    process_changes(service)
    event = service.store.list("NOTIFICATION#parent")[0]
    outbox = service.store.list("OUTBOX")[0]
    assert event["id"] == outbox["id"]
    assert outbox["status"] == "pending"
    assert send_pending(service) == {"sent": 0, "email": "disabled"}


def test_unsubscribe_cancels_email_before_delivery(monitored, monkeypatch):
    service, current = monitored
    service.config.email_from = "school@example.org"
    sub = subscribe(service, "parent", "school", 4, "regular", True, "verified@example.org")
    process_changes(service)
    current["fingerprint"] = "new"
    process_changes(service)
    latest = service.store.get("SUBSCRIPTION", sub["id"])
    service.store.delete("SUBSCRIPTION", sub["id"], latest["version"])
    class NoEmailExpected:
        def send_email(self, **kwargs):
            pytest.fail("An unsubscribed parent must not receive email")
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: NoEmailExpected())
    service.config.aws = True
    assert send_pending(service)["sent"] == 0
    assert service.store.list("OUTBOX")[0]["status"] == "cancelled"


def test_email_send_marks_event_once_without_real_network(monitored, monkeypatch):
    service, current = monitored
    service.config.email_from = "school@example.org"
    subscribe(service, "parent", "school", 4, "regular", True, "verified@example.org")
    process_changes(service)
    current["fingerprint"] = "new"
    process_changes(service)
    calls = []
    class FakeSes:
        def send_email(self, **kwargs):
            calls.append(kwargs)
            return {"MessageId": "test-message"}
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: FakeSes())
    service.config.aws = True
    assert send_pending(service)["sent"] == 1
    assert send_pending(service)["sent"] == 0
    assert len(calls) == 1
    assert service.store.list("OUTBOX")[0]["status"] == "sent"
    assert "Event: change-" in calls[0]["Message"]["Body"]["Text"]["Data"]
