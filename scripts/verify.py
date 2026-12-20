#!/usr/bin/env python3
"""Run deterministic tests and, when installed, AWS template validation."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(command: list[str]) -> None:
    print("Running:", " ".join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


if __name__ == "__main__":
    run([sys.executable, "-m", "pytest", "-q"])
    if shutil.which("sam"):
        run(["sam", "validate", "--template-file", "infra/template.yaml", "--lint", "--region", "ap-south-1"])
    elif shutil.which("cfn-lint"):
        run(["cfn-lint", "--template", "infra/template.yaml", "--regions", "ap-south-1"])
    else:
        print("AWS template check skipped: install AWS SAM CLI or cfn-lint. No cloud deployment was performed.")
