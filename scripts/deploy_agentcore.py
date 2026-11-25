#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Redeploy an agent to its Amazon Bedrock AgentCore Runtime (Lab 4).

The CloudFormation template infra/agentcore-compliance.yaml creates the runtime and
its execution role from a deployment zip in an S3 bucket you own, and you record the
runtime ARN in .agentcore.json (docs/lab-4-agentcore-runtime.md). This script only
UPDATES that runtime with fresh code:
  1. packages agent.py + arm64 Linux dependencies into deployment.zip (via uv)
  2. uploads the zip to the runtime's code bucket, same key the stack used
  3. calls UpdateAgentRuntime and waits for READY

Usage:
    python scripts/deploy_agentcore.py compliance    # redeploy one agent
    python scripts/deploy_agentcore.py               # every agent in .agentcore.json
Idempotent: every run replaces the zip and updates the runtime in place.

Other agents: create a runtime once (console, CLI, or a copy of
infra/agentcore-compliance.yaml), add its ARN to .agentcore.json under the agent
folder's name, and this same loop redeploys it.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / "agentcore"
ARN_FILE = ROOT / ".agentcore.json"


def log(msg: str) -> None:
    print(f"[deploy-agentcore] {msg}", flush=True)


def runtime_arns() -> dict[str, str]:
    """agent name -> runtime ARN, from .agentcore.json (AGENTCORE_COMPLIANCE_ARN overrides)."""
    env_arn = os.environ.get("AGENTCORE_COMPLIANCE_ARN")
    arns = json.loads(ARN_FILE.read_text()) if ARN_FILE.exists() else {}
    if env_arn:
        arns["compliance"] = env_arn
    return arns


def package(agent_dir: Path, build_dir: Path) -> Path:
    """agent.py + arm64 deps -> deployment.zip (AgentCore code runtimes are arm64)."""
    work = build_dir / agent_dir.name
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    # Fixed argv, no shell. `uv` is resolved through PATH (~/.local/bin, where the
    # uv installer puts it, is prepended so a non-login shell finds it too), and
    # every path argument is derived from this repository's own folder layout.
    env = {**os.environ,
           "PATH": f"{Path.home() / '.local/bin'}{os.pathsep}{os.environ.get('PATH', '')}"}
    if not shutil.which("uv", path=env["PATH"]):
        raise SystemExit("uv not found; install it: "
                         "https://docs.astral.sh/uv/getting-started/installation/")
    subprocess.run(  # nosec B603
        ["uv", "pip", "install",
         "--python-platform", "aarch64-manylinux2014", "--python-version", "3.13",
         "--target", str(work), "--only-binary=:all:", "--quiet",
         "-r", str(agent_dir / "requirements.txt")],
        check=True, env=env,
    )
    shutil.copy(agent_dir / "agent.py", work / "agent.py")
    zip_path = build_dir / f"{agent_dir.name}.zip"
    zip_path.unlink(missing_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(work.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(work))
    return zip_path


def redeploy(agent_dir: Path, arn: str) -> str:
    if not arn.startswith("arn:") or arn.count(":") < 5:
        raise SystemExit(f"{ARN_FILE} holds '{arn}', which is not a runtime ARN; record the "
                         "ARN again (docs/lab-4-agentcore-runtime.md) and retry")
    # The ARN names its own region and runtime id; never let config disagree with it.
    region = arn.split(":")[3]
    runtime_id = arn.rsplit("/", 1)[-1]
    control = boto3.client("bedrock-agentcore-control", region_name=region)
    s3 = boto3.client("s3", region_name=region)

    current = control.get_agent_runtime(agentRuntimeId=runtime_id)
    code_cfg = current["agentRuntimeArtifact"]["codeConfiguration"]
    bucket, key = code_cfg["code"]["s3"]["bucket"], code_cfg["code"]["s3"]["prefix"]

    zip_path = package(agent_dir, ROOT / ".build")
    s3.upload_file(str(zip_path), bucket, key)
    sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    log(f"uploaded s3://{bucket}/{key} ({zip_path.stat().st_size // 1024} KB)")

    # Same artifact location, role and network as the stack configured; the env var
    # carries the new zip's hash so the update is visible (CloudFormation will
    # report this runtime as drifted afterwards - expected, see the Lab 4 page).
    env_vars = dict(current.get("environmentVariables") or {})
    env_vars["ARTIFACT_SHA256"] = sha
    control.update_agent_runtime(
        agentRuntimeId=runtime_id,
        agentRuntimeArtifact={"codeConfiguration": {
            "code": {"s3": {"bucket": bucket, "prefix": key}},
            "runtime": code_cfg["runtime"],
            "entryPoint": code_cfg["entryPoint"],
        }},
        roleArn=current["roleArn"],
        networkConfiguration={"networkMode": current["networkConfiguration"]["networkMode"]},
        environmentVariables=env_vars,
    )
    log(f"updating runtime {current['agentRuntimeName']}")
    for _ in range(60):
        status = control.get_agent_runtime(agentRuntimeId=runtime_id)["status"]
        if status == "READY":
            log(f"{current['agentRuntimeName']} READY: {arn}")
            return arn
        if status.startswith(("CREATE_FAILED", "UPDATE_FAILED", "DELETE")):
            raise RuntimeError(f"{current['agentRuntimeName']} entered {status}")
        # Deliberate wait between status checks while the runtime updates (5 minutes at most).
        time.sleep(5)  # nosemgrep
    raise TimeoutError(f"{current['agentRuntimeName']} not READY after 5 minutes")


def main() -> int:
    arns = runtime_arns()
    wanted = sys.argv[1:] or sorted(arns)
    if not wanted:
        log(f"nothing to deploy: {ARN_FILE} is missing or empty (create the runtime and "
            "record its ARN first: docs/lab-4-agentcore-runtime.md)")
        return 1
    for name in wanted:
        agent_dir = AGENTS_DIR / name
        if not (agent_dir / "agent.py").exists():
            log(f"skipping {name}: no {agent_dir / 'agent.py'}")
            continue
        if name not in arns:
            log(f"skipping {name}: no runtime ARN for it in {ARN_FILE}")
            continue
        redeploy(agent_dir, arns[name])
    return 0


if __name__ == "__main__":
    sys.exit(main())
