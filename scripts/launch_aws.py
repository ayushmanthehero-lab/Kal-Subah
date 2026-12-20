#!/usr/bin/env python3
"""Read-only AWS launch preflight by default; --deploy explicitly provisions.

Run in AWS CloudShell with AWS CLI, SAM CLI and Python 3.12 available. Existing
stacks require --update, and their parameter values are preserved. No IAM user,
parent account, reviewer account, SES identity or email is created by this helper.
The template creates the application's service roles and Cognito user pool.
"""
from __future__ import annotations

import argparse
from collections import Counter
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "infra" / "template.yaml"
READY_STATUSES = {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}


class LaunchError(RuntimeError):
    pass


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", required=True, help="Explicit AWS Region, for example ap-south-1")
    parser.add_argument("--stack", "--stack-name", dest="stack_name", required=True,
                        help="Dedicated Kal Subah CloudFormation stack")
    parser.add_argument("--auth-prefix", help="Unique Cognito domain prefix (required for a new stack)")
    parser.add_argument("--profile", help="Optional AWS CLI/SDK profile; CloudShell normally uses its session")
    parser.add_argument("--deploy", action="store_true", help="Build, provision, configure and publish after preflight")
    parser.add_argument("--update", action="store_true", help="Explicitly permit updating this existing Kal Subah stack")
    parser.add_argument("--enable-schedules", action="store_true",
                        help="Set EnableSchedules=true; individual sources must also have monitor_enabled=true")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d+", args.region):
        parser.error("Use an AWS Region identifier such as ap-south-1")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,127}", args.stack_name):
        parser.error("Stack names must start with a letter and contain only letters, digits and hyphens")
    if args.auth_prefix is not None and not re.fullmatch(r"[a-z][a-z0-9-]{1,22}[a-z0-9]", args.auth_prefix):
        parser.error("Auth prefix must be 3–24 lowercase letters, digits or hyphens; start with a letter, end alphanumeric")
    return args


def _environment():
    env = os.environ.copy()
    env["AWS_PAGER"] = ""
    env["AWS_CLI_AUTO_PROMPT"] = "off"
    env["SAM_CLI_TELEMETRY"] = "0"
    return env


def _capture(command, timeout=45):
    try:
        return subprocess.run(command, cwd=ROOT, env=_environment(), text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"Could not complete {Path(command[0]).name}: {exc}") from exc


def _error_text(result):
    # Keep errors useful without dumping environment variables or credentials.
    text = result.stderr.strip() or result.stdout.strip() or f"exit code {result.returncode}"
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text)[:1800]


def _aws(args, *command):
    options = ["--region", args.region, "--output", "json", "--no-cli-pager"]
    if args.profile:
        options += ["--profile", args.profile]
    return ["aws", *command, *options]


def _json_result(result, operation):
    if result.returncode:
        raise LaunchError(f"{operation}: {_error_text(result)}")
    try:
        value = json.loads(result.stdout)
    except ValueError as exc:
        raise LaunchError(f"{operation} did not return valid JSON") from exc
    if not isinstance(value, dict):
        raise LaunchError(f"{operation} returned an unexpected response")
    return value


def _stack(args):
    result = _capture(_aws(args, "cloudformation", "describe-stacks", "--stack-name", args.stack_name))
    if result.returncode:
        # AccessDenied, an expired session, a disabled Region or a failed network
        # request must never be mistaken for permission to create a new stack.
        if "ValidationError" in result.stderr and re.search(r"Stack with id .+ does not exist", result.stderr):
            return None
        raise LaunchError("Could not establish whether the stack exists: " + _error_text(result))
    payload = _json_result(result, "Describe stack")
    stacks = payload.get("Stacks", [])
    if len(stacks) != 1 or stacks[0].get("StackName") != args.stack_name:
        raise LaunchError("Stack lookup did not identify exactly the requested stack")
    return stacks[0]


def deployment_parameters(args, existing):
    """Preserve all non-secret current parameters; never silently reset defaults."""
    if existing is None:
        if args.update:
            raise LaunchError("--update was selected, but this stack does not exist. Remove it only if a new stack is intended.")
        if not args.auth_prefix:
            raise LaunchError("A new stack needs --auth-prefix, for example --auth-prefix kal-subah-ayushman")
        return {"AuthDomainPrefix": args.auth_prefix,
                "EnableSchedules": "true" if args.enable_schedules else "false"}
    if not args.update:
        raise LaunchError("This stack already exists. Nothing will be overwritten. Review it and pass --update explicitly.")
    if existing.get("StackStatus") not in READY_STATUSES:
        raise LaunchError("The existing stack is not ready for an update: " + str(existing.get("StackStatus")))
    if not existing.get("Description", "").startswith("Kal Subah:"):
        raise LaunchError("The existing stack is not identified as this Kal Subah application; choose a dedicated stack name.")
    params = {item["ParameterKey"]: item.get("ParameterValue", "") for item in existing.get("Parameters", [])}
    if not params.get("AuthDomainPrefix") or "EnableSchedules" not in params:
        raise LaunchError("The existing stack lacks expected Kal Subah parameters; use the manual deployment guide.")
    if any(value == "****" for value in params.values()):
        raise LaunchError("A masked stack parameter cannot be safely preserved by this helper. Use a reviewed CloudFormation update with UsePreviousValue.")
    if args.auth_prefix and args.auth_prefix != params["AuthDomainPrefix"]:
        raise LaunchError("Changing an existing login domain is outside this helper. Keep its current --auth-prefix or omit that option.")
    if args.enable_schedules:
        params["EnableSchedules"] = "true"
    return params


def _parameter_argument(parameters):
    # SAM parses this syntax itself. subprocess never invokes a shell. Quotes
    # preserve spaces/commas in existing cron expressions or ARN lists.
    def quote(value):
        return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'
    return " ".join(f"ParameterKey={key},ParameterValue={quote(value)}" for key, value in sorted(parameters.items()))


def _resources():
    contents = TEMPLATE.read_text(encoding="utf-8")
    return Counter(re.findall(r"^    Type:\s*(AWS::[A-Za-z0-9:]+)\s*$", contents, re.M))


def preflight(args):
    print("Kal Subah — AWS launch preflight")
    print("Target stack:", args.stack_name)
    print("Region:", args.region)
    print("Mode:", "explicit deployment" if args.deploy else "read-only checks; no resources will be created")
    problems = []
    if platform.system() != "Linux" or platform.machine().lower() not in {"x86_64", "amd64"}:
        problems.append("This helper performs native Linux x86_64 builds. Use AWS CloudShell; use the manual container workflow for Windows/macOS or ARM hosts.")
    tools = {}
    for name in ("aws", "sam", "python3.12"):
        executable = shutil.which(name)
        tools[name] = executable
        if executable is None:
            problems.append(f"Missing {name} on PATH")
            print(f"[MISSING] {name}")
            continue
        try:
            result = _capture([executable, "--version"], timeout=15)
            if result.returncode:
                raise LaunchError(_error_text(result))
            version = (result.stdout.strip() or result.stderr.strip()).splitlines()[0]
            print(f"[FOUND] {name}: {version}")
            if name == "python3.12" and not re.match(r"Python 3\.12(?:\.|$)", version):
                problems.append("python3.12 does not identify itself as Python 3.12")
        except LaunchError as exc:
            problems.append(str(exc))
    if importlib.util.find_spec("boto3") is None:
        problems.append("The Python interpreter running this helper needs boto3 for aws_configure.py / aws_publish.py")
        print("[MISSING] boto3 for", sys.executable)
    else:
        print("[FOUND] boto3 for post-deployment configuration")
    if not TEMPLATE.is_file():
        problems.append("infra/template.yaml is missing")
    else:
        print("\nResources declared in the reviewed template:")
        for kind, count in sorted(_resources().items()):
            print(f"  {count:2}  {kind}")
    print("\nCosts depend on usage. S3 storage/versioning, DynamoDB/PITR, CloudFront, API/Lambda,")
    print("CloudWatch and Cognito can incur charges. Scanned-document OCR uses Textract;")
    print("optional Bedrock drafts and SES email add their own usage charges when configured.")
    print("This helper does not enable a Bedrock model, create an SES identity, send email, or create user accounts.")
    existing = None
    parameters = None
    if tools["aws"]:
        try:
            who = _json_result(_capture(_aws(args, "sts", "get-caller-identity")), "AWS session")
            account = who.get("Account", "")
            if not re.fullmatch(r"\d{12}", account):
                raise LaunchError("AWS identity response did not contain a valid account identifier")
            print("\n[AWS SESSION] Account ending", account[-4:])
            print("Confirm that the CloudShell account and Region are the intended deployment destination.")
            existing = _stack(args)
            print("[STACK]", "New stack" if existing is None else existing["StackStatus"])
            parameters = deployment_parameters(args, existing)
            print("[PARAMETERS]", "New-stack defaults" if existing is None else "Preserving every existing parameter value")
            print("[SCHEDULES]", parameters["EnableSchedules"])
            if parameters["EnableSchedules"] == "true":
                print("Scheduled jobs can run; only sources with monitor_enabled=true are checked. Approval remains manual.")
            else:
                print("Automatic source/notification schedules stay off. Review sources before enabling them.")
        except LaunchError as exc:
            problems.append(str(exc))
    else:
        print("\n[NOT CHECKED] AWS identity and stack existence: AWS CLI is unavailable.")
    if problems:
        print("\nPreflight could not establish deployment readiness:")
        for issue in problems:
            print(" -", issue)
        print("No deployment was started. See docs/LAUNCH_ON_AWS.md for the matching setup step.")
        return None
    print("\nPreflight passed. Account permissions for resource creation are still verified by CloudFormation at deploy time.")
    return parameters


def _run(command, label, timeout=2700):
    print("\n" + label, flush=True)
    # No shell, credentials, or command-string interpolation. Let SAM show its
    # change set and CloudFormation events so failures are reviewable.
    try:
        result = subprocess.run(command, cwd=ROOT, env=_environment(), timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"{label}: {exc}. Check the stack before retrying; an AWS operation may still be running.") from exc
    if result.returncode:
        raise LaunchError(f"{label} failed (exit {result.returncode}). Check the shown error and CloudFormation events before retrying.")


def _public_check(url, *, json_health=False):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise LaunchError("Deployment returned a non-HTTPS or credential-bearing public endpoint")
    try:
        with urlopen(url, timeout=20) as result:
            body = result.read(100_000)
            if result.status != 200:
                raise LaunchError("Public endpoint returned HTTP " + str(result.status))
        if json_health and json.loads(body).get("status") != "ok":
            raise LaunchError("API health response did not report ok")
        if not json_health and b"Kal Subah" not in body:
            raise LaunchError("Website did not contain the expected Kal Subah page")
    except LaunchError:
        raise
    except Exception as exc:
        raise LaunchError(f"Public endpoint check failed ({type(exc).__name__}): {url}") from exc


def deploy(args, parameters):
    build_dir = ROOT / ".aws-sam" / ("launch-" + args.stack_name)
    profile = ["--profile", args.profile] if args.profile else []
    with tempfile.TemporaryDirectory(prefix="kal-subah-sam-") as temporary:
        config = Path(temporary) / "samconfig.toml"
        # Prevent an unrelated saved samconfig from silently changing region,
        # destination, parameter values, permissions or container build mode.
        config.write_text("version = 0.1\n", encoding="utf-8")
        common = ["--config-file", str(config), "--region", args.region, *profile]
        _run(["sam", "build", "--template-file", str(TEMPLATE), "--build-dir", str(build_dir),
              "--no-cached", "--no-use-container", *common], "Building Python 3.12 Lambda artifacts locally")
        # Recheck existence immediately before provisioning. A preflight race
        # must not turn a new-stack command into an unintended stack update.
        current = _stack(args)
        current_parameters = deployment_parameters(args, current)
        if current_parameters != parameters:
            raise LaunchError("The stack parameters changed after preflight. Rerun preflight and review the new state.")
        _run(["sam", "deploy", "--template-file", str(build_dir / "template.yaml"),
              "--stack-name", args.stack_name, "--resolve-s3", "--capabilities", "CAPABILITY_IAM",
              "--no-confirm-changeset", "--no-fail-on-empty-changeset", "--no-disable-rollback",
              "--parameter-overrides", _parameter_argument(parameters), *common],
             "Deploying the reviewed AWS resources")
    stack = _stack(args)
    if stack is None or stack.get("StackStatus") not in READY_STATUSES:
        raise LaunchError("CloudFormation has not reached a ready state. Configuration and publishing were not attempted.")
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack.get("Outputs", [])}
    needed = {"WebsiteUrl", "ApiUrl", "CloudFrontDistributionId"}
    if not needed.issubset(outputs):
        raise LaunchError("Ready stack lacks required outputs; inspect CloudFormation before publishing.")
    helper_args = ["--stack-name", args.stack_name, "--region", args.region, *profile]
    _run([sys.executable, str(ROOT / "scripts" / "aws_configure.py"), *helper_args],
         "Configuring Cognito redirects and public frontend settings", timeout=120)
    print("\nPublishing frontend files and requesting CloudFront refresh", flush=True)
    publish = _capture([sys.executable, str(ROOT / "scripts" / "aws_publish.py"), *helper_args], timeout=300)
    if publish.stdout:
        print(publish.stdout, end="" if publish.stdout.endswith("\n") else "\n")
    if publish.returncode:
        raise LaunchError("Frontend publishing failed: " + _error_text(publish))
    match = re.search(r"CloudFront invalidation:\s*([A-Za-z0-9]+)", publish.stdout)
    if not match:
        raise LaunchError("Frontend uploaded, but the invalidation ID was not returned. Check CloudFront before announcing availability.")
    _run(_aws(args, "cloudfront", "wait", "invalidation-completed", "--distribution-id",
              outputs["CloudFrontDistributionId"], "--id", match.group(1)),
         "Waiting for the frontend refresh to complete", timeout=1200)
    _public_check(outputs["ApiUrl"].rstrip("/") + "/api/health", json_health=True)
    _public_check(outputs["WebsiteUrl"].rstrip("/") + "/")
    print("\nDeployment and public endpoint checks completed.")
    print("Website:", outputs["WebsiteUrl"])
    print("API:", outputs["ApiUrl"])
    print("This confirms hosting, not school-data coverage. Finish the reviewer/source acceptance steps in docs/LAUNCH_ON_AWS.md.")


def main(argv=None):
    args = arguments(argv)
    try:
        parameters = preflight(args)
        if parameters is None:
            return 2
        if not args.deploy:
            print("To perform this reviewed plan, rerun the same command with --deploy.")
            return 0
        deploy(args, parameters)
        return 0
    except (LaunchError, KeyboardInterrupt) as exc:
        print("\nLaunch stopped:", str(exc) or "Interrupted", file=sys.stderr)
        print("Inspect the current stack and public site before retrying; no completion is being claimed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
