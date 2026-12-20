#!/usr/bin/env python3
"""Inspect real public sources without approving instructions or faking health.

Default: network discovery only, no SQLite/DynamoDB/S3 writes. --collect uses the
existing local Service.check_source pipeline, preserves originals and leaves new
documents pending review. For the deployed service, use its authenticated review
desk, which runs with the AWS stack's IAM configuration.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="append", dest="source_ids",
                        help="Source ID; repeat to check several. Default: registered built-in public sources")
    parser.add_argument("--collect", action="store_true", help="Persist a complete local Service.check_source run; no approvals")
    parser.add_argument("--data-dir", type=Path,
                        help="Local collection directory outside the source package; default: ~/KalSubah-data")
    parser.add_argument("--registry", type=Path,
                        help="Read-only discovery: JSON array of registered source records, or object with a sources array")
    parser.add_argument("--json", action="store_true", help="Print machine-readable checks and failure details")
    args = parser.parse_args(argv)
    if args.registry and args.collect:
        parser.error("--registry is discovery-only. Register sources in the review desk before collecting them.")
    if args.data_dir and not args.collect:
        parser.error("--data-dir is used only with --collect; discovery does not open a database")
    return args


def _outside_package(path):
    path = path.expanduser().resolve()
    if path == ROOT or ROOT in path.parents:
        raise ValueError("Choose a data directory outside this source package so live records cannot enter a release ZIP")
    return path


def _public_sources(args):
    from kal_subah.fixtures import get_sources
    from kal_subah.models import Source
    if args.registry:
        contents = args.registry.read_text(encoding="utf-8")
        if len(contents) > 500_000:
            raise ValueError("Source registry exceeds the 500 KB CLI limit")
        raw = json.loads(contents)
        raw = raw.get("sources") if isinstance(raw, dict) else raw
        if not isinstance(raw, list) or not 1 <= len(raw) <= 30:
            raise ValueError("Registry must contain 1–30 source records")
        sources = [Source.model_validate(source).model_dump(mode="json") for source in raw]
    else:
        sources = get_sources()
    ids = [source["id"] for source in sources]
    if len(ids) != len(set(ids)):
        raise ValueError("Registry contains duplicate source IDs")
    return sources


def main(argv=None):
    args = arguments(argv)
    mode = "collect_local" if args.collect else "discovery_only"
    report = {"mode": mode, "started_at": datetime.now(timezone.utc).isoformat(), "checks": [],
              "instructions_approved": False,
              "note": "Listing discovery is not attendance advice or a complete historical baseline."}
    try:
        # Refuse ambiguous cloud/local storage modes. A workstation credential
        # chain is not a substitute for the authenticated production reviewer.
        if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or os.environ.get("APP_ENV") == "aws" or os.environ.get("STORE_BACKEND") == "dynamodb":
            raise ValueError("Use the deployed authenticated review desk for AWS collection. This CLI checks public sources or collects into an isolated local store.")
        from kal_subah.acquisition import download
        from kal_subah.connectors import collect_listing
        from kal_subah.settings import Settings
        service = None
        if args.collect:
            data_dir = _outside_package(args.data_dir or Path.home() / "KalSubah-data")
            from kal_subah.repository import create_store
            from kal_subah.service import Service
            config = Settings(aws=False, store_backend="sqlite", data_dir=data_dir)
            service = Service(create_store(config), config)
            service.seed()
            sources = service.store.list("SOURCE")
            report["data_directory"] = str(data_dir)
        else:
            config = Settings(aws=False, store_backend="sqlite")
            sources = _public_sources(args)
        wanted = set(args.source_ids or [source["id"] for source in sources if source.get("connector_type") != "manual"])
        unknown = wanted - {source["id"] for source in sources}
        if unknown:
            raise ValueError("Unknown source IDs: " + ", ".join(sorted(unknown)))
        for source in sources:
            if source["id"] not in wanted:
                continue
            check = {"source_id": source["id"], "source_name": source["name"], "source_url": source["url"]}
            try:
                if service is None:
                    listing = collect_listing(source, config, fetch=download)
                    check.update(status="discovered", **asdict(listing))
                else:
                    current = service.check_source(source["id"])
                    keys = ("status", "last_checked_at", "last_success_at", "pending_review", "coverage_review_required",
                            "coverage_note", "checked_pages", "window_start", "oldest_listing_date", "discovered_count",
                            "excluded_count", "selected_count", "listing_scope")
                    check.update({key: current.get(key) for key in keys})
                    check["status"] = "collected_pending_review" if current.get("pending_review") else "collected"
                    check["documents"] = [{"id": item["id"], "status": item["status"], "url": item["url"]}
                                          for item in service.store.list("DOCUMENT") if item["source_id"] == source["id"]]
                check["completed_at"] = datetime.now(timezone.utc).isoformat()
            except Exception as exc:
                check.update(status="failed", error_type=type(exc).__name__, error=str(exc)[:1500],
                             completed_at=datetime.now(timezone.utc).isoformat())
            report["checks"].append(check)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("Kal Subah public source check —", mode)
        if "data_directory" in report:
            print("Local evidence directory:", report["data_directory"])
        for check in report["checks"]:
            print("\n" + check["source_name"] + " [" + check["status"] + "]")
            if check.get("error"):
                print(check["error_type"] + ": " + check["error"])
                continue
            print("Selected documents:", check.get("selected_count", "see review queue"))
            print("Listing pages checked:", len(check.get("checked_pages") or []))
            print("Coverage:", check.get("coverage_note", "Requires reviewer confirmation"))
        if "error" in report:
            print("\nCheck could not start:", report["error"])
        print("\nNo instructions were approved. A successful discovery does not establish tomorrow's attendance.")
    return 1 if "error" in report or any(check["status"] == "failed" for check in report["checks"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
