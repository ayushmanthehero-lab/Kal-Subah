"""Helpers shared by deployment scripts. Uses the AWS SDK credential chain."""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def arguments(description: str):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--stack-name", default="kal-subah")
    parser.add_argument("--region", default="ap-south-1")
    parser.add_argument("--profile", help="Optional AWS CLI/SDK profile name")
    return parser.parse_args()


def session_and_outputs(args):
    import boto3
    session = boto3.Session(region_name=args.region, profile_name=args.profile)
    response = session.client("cloudformation").describe_stacks(StackName=args.stack_name)
    stack = response["Stacks"][0]
    if stack["StackStatus"] not in ("CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"):
        raise SystemExit(f"Stack is not ready: {stack['StackStatus']}")
    return session, {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}


def required(outputs: dict, *names: str) -> None:
    missing = [name for name in names if not outputs.get(name)]
    if missing:
        raise SystemExit("Missing stack outputs: " + ", ".join(missing))
