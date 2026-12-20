"""Small versioned repository with SQLite and DynamoDB implementations.

Every read returns the record version. Writes require an expected version when
updating existing data. Approval uses a transaction so reviewed content and its
audit entry commit together. JSON data is stored as a string to avoid float/Decimal
differences across adapters. No business validity depends on DynamoDB TTL.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .settings import Settings


class ConflictError(Exception):
    pass


class Store:
    def get(self, kind: str, identifier: str) -> dict | None:
        raise NotImplementedError

    def list(self, kind: str, limit: int = 1000) -> list[dict]:
        raise NotImplementedError

    def put(self, kind: str, identifier: str, payload: dict, expected_version: int | None = None) -> dict:
        self.atomic([(kind, identifier, payload, expected_version)])
        return self.get(kind, identifier)  # type: ignore

    def atomic(self, writes: list[tuple[str, str, dict, int | None]]) -> None:
        raise NotImplementedError

    def delete(self, kind: str, identifier: str, expected_version: int) -> None:
        raise NotImplementedError


def _encode(payload: dict) -> str:
    obj = {k: v for k, v in payload.items() if k != "version"}
    encoded = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > 350_000:
        raise ValueError("Record too large for this bounded pilot; retain the original and review a shorter independently scoped notice")
    return encoded


class SQLiteStore(Store):
    def __init__(self, path: Path | str):
        self.path = str(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA busy_timeout=5000")
        self.db.execute("CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,version INTEGER NOT NULL,PRIMARY KEY(kind,id))")

    def get(self, kind: str, identifier: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT payload,version FROM records WHERE kind=? AND id=?", (kind, identifier)).fetchone()
        return {**json.loads(row[0]), "version": row[1]} if row else None

    def list(self, kind: str, limit: int = 1000) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT payload,version FROM records WHERE kind=? ORDER BY id LIMIT ?", (kind, limit + 1)).fetchall()
        if len(rows) > limit:
            raise RuntimeError(f"Collection {kind} exceeds the configured {limit}-record pilot limit; narrow or paginate the deployment before expanding coverage")
        return [{**json.loads(row[0]), "version": row[1]} for row in rows]

    def atomic(self, writes: list[tuple[str, str, dict, int | None]]) -> None:
        if not 1 <= len(writes) <= 100:
            raise ValueError("Transaction size must be between 1 and 100")
        if len({(k, i) for k, i, _, _ in writes}) != len(writes):
            raise ValueError("Duplicate transaction target")
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                for kind, identifier, payload, expected in writes:
                    row = self.db.execute("SELECT version FROM records WHERE kind=? AND id=?", (kind, identifier)).fetchone()
                    current = row[0] if row else 0
                    if expected is None:
                        expected = 0  # omission is create-only, never blind overwrite
                    if current != expected:
                        raise ConflictError("This record changed. Reload and review the latest version.")
                    self.db.execute("INSERT INTO records(kind,id,payload,version) VALUES(?,?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload,version=excluded.version", (kind, identifier, _encode(payload), current + 1))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def delete(self, kind: str, identifier: str, expected_version: int) -> None:
        with self.lock:
            cur = self.db.execute("DELETE FROM records WHERE kind=? AND id=? AND version=?", (kind, identifier, expected_version))
            if not cur.rowcount:
                raise ConflictError("This record changed or was already deleted")


class DynamoStore(Store):
    def __init__(self, table_name: str, region: str):
        import boto3
        self.client = boto3.client("dynamodb", region_name=region)
        self.table_name = table_name

    @staticmethod
    def _decode(item: dict) -> dict:
        return {**json.loads(item["payload"]["S"]), "version": int(item["version"]["N"])}

    def get(self, kind: str, identifier: str) -> dict | None:
        result = self.client.get_item(TableName=self.table_name, Key={"pk": {"S": kind}, "sk": {"S": identifier}}, ConsistentRead=True)
        return self._decode(result["Item"]) if "Item" in result else None

    def list(self, kind: str, limit: int = 1000) -> list[dict]:
        items: list[dict] = []
        kwargs: dict[str, Any] = {"TableName": self.table_name, "KeyConditionExpression": "pk = :kind", "ExpressionAttributeValues": {":kind": {"S": kind}}, "ConsistentRead": True}
        while True:
            page = self.client.query(**kwargs)
            items.extend(self._decode(i) for i in page.get("Items", []))
            if len(items) > limit:
                raise RuntimeError(f"Collection {kind} exceeds the configured pilot limit; do not silently truncate decisions")
            if not page.get("LastEvaluatedKey"):
                return items
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def atomic(self, writes: list[tuple[str, str, dict, int | None]]) -> None:
        if not 1 <= len(writes) <= 100:
            raise ValueError("Transaction size must be between 1 and 100")
        if len({(k, i) for k, i, _, _ in writes}) != len(writes):
            raise ValueError("Duplicate transaction target")
        tx = []
        for kind, identifier, payload, expected in writes:
            expected = expected or 0
            encoded = _encode(payload)
            put: dict[str, Any] = {"TableName": self.table_name, "Item": {"pk": {"S": kind}, "sk": {"S": identifier}, "payload": {"S": encoded}, "version": {"N": str(expected + 1)}}, "ConditionExpression": "attribute_not_exists(pk)" if expected == 0 else "#v = :expected"}
            if expected:
                put.update(ExpressionAttributeNames={"#v": "version"}, ExpressionAttributeValues={":expected": {"N": str(expected)}})
            tx.append({"Put": put})
        try:
            self.client.transact_write_items(TransactItems=tx)
        except self.client.exceptions.TransactionCanceledException as exc:
            reasons = exc.response.get("CancellationReasons", [])
            if any(r.get("Code") == "ConditionalCheckFailed" for r in reasons):
                raise ConflictError("This record changed. Reload and review the latest version.") from exc
            raise

    def delete(self, kind: str, identifier: str, expected_version: int) -> None:
        try:
            self.client.delete_item(TableName=self.table_name, Key={"pk": {"S": kind}, "sk": {"S": identifier}}, ConditionExpression="#v = :version", ExpressionAttributeNames={"#v": "version"}, ExpressionAttributeValues={":version": {"N": str(expected_version)}})
        except self.client.exceptions.ConditionalCheckFailedException as exc:
            raise ConflictError("This record changed or was already deleted") from exc


def create_store(config: Settings) -> Store:
    config.validate()
    if config.store_backend == "dynamodb":
        return DynamoStore(config.table_name, config.region)
    return SQLiteStore(config.data_dir / "kal_subah.sqlite3")
