# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Compliance Agent (Lab 3 stretch): reviews the creative package against market
rules before activation. Wire it in with one line -- see extras/__init__.py.

Lab 4: the same agent can run REMOTELY on an Amazon Bedrock AgentCore Runtime.
Pick "agentcore" in the UI dropdown (or --add-agent compliance:agentcore). The
runtime hosts agentcore/compliance/agent.py - identical logic, production
packaging. Fallback-first still applies: if the runtime is unreachable, the
local deterministic screen answers and the badge shows "fallback".
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from ... import models
from ..base import AgentTrace, PipelineAgent

ARN_FILE = Path(__file__).resolve().parents[3] / ".agentcore.json"

# Category-level rules the deterministic fallback screens against.
BANNED_PHRASES = {
    "skincare": ["cure", "cures", "treats", "clinically proven", "dermatologist approved"],
    "gaming_accessories": ["best in class", "beats", "better than"],
    "live_events": ["official partner", "sponsored by"],
    "_all": ["guaranteed", "risk-free", "#1", "no.1"],
}


def runtime_arn() -> str | None:
    """Where the compliance runtime lives: env override, else the file the
    deploy script writes (scripts/deploy_agentcore.py)."""
    arn = os.environ.get("AGENTCORE_COMPLIANCE_ARN")
    if arn:
        return arn
    if ARN_FILE.exists():
        try:
            return json.loads(ARN_FILE.read_text()).get("compliance")
        except ValueError:
            return None
    return None


class ComplianceAgent(PipelineAgent):
    """Reviews ad creative for claims, partnerships and competitor references before launch."""

    name = "compliance"
    ui_options = ["local", "agentcore"]

    def __init__(self, option: str = "local"):
        self.option = option or "local"

    def run(self, ctx: dict, *, offline: bool = False) -> AgentTrace:
        if self.option != "agentcore":
            return super().run(ctx, offline=offline)

        # Remote path (Lab 4): invoke the AgentCore Runtime; fall back local.
        start = time.time()
        trace = AgentTrace(agent=self.name)
        arn = runtime_arn()
        try:
            if offline:
                raise models.ModelUnavailable("offline mode")
            if not arn:
                raise models.ModelUnavailable(
                    "no compliance runtime recorded in .agentcore.json "
                    "(see docs/lab-4-agentcore-runtime.md)")
            trace.output = self._invoke_runtime(arn, ctx)
            trace.model_id = f"agentcore:{arn.rsplit('/', 1)[-1]}"
        except Exception as exc:  # noqa: BLE001 - unreachable runtime must not stall the run
            trace.output = self.fallback(ctx)
            trace.output["reasoning"] += f" (AgentCore runtime unavailable: {exc})"
            trace.source = "fallback"
            trace.fallback_reason = f"AgentCore runtime unavailable: {exc}"
        trace.reasoning = str(trace.output.get("reasoning", ""))
        trace.duration_s = round(time.time() - start, 2)
        return trace

    def _invoke_runtime(self, arn: str, ctx: dict) -> dict:
        import boto3

        # The ARN names its own region - never let client config disagree with it.
        region = arn.split(":")[3] if arn.count(":") >= 4 else models.REGION
        client = boto3.client("bedrock-agentcore", region_name=region)
        payload = json.dumps({
            "product_category": ctx["brief"].product_category,
            "creative": ctx["creative"],
        })
        resp = client.invoke_agent_runtime(
            agentRuntimeArn=arn,
            runtimeSessionId=uuid.uuid4().hex + uuid.uuid4().hex[:8],
            payload=payload.encode(),
            contentType="application/json",
            accept="application/json",
        )
        body = resp["response"].read() if hasattr(resp.get("response"), "read") else resp.get("response", b"{}")
        output = json.loads(body)
        output.setdefault("status", "warn")
        output.setdefault("findings", [])
        return output

    def system_prompt(self) -> str:
        return (
            "You are the Compliance agent reviewing ad creative before launch. Check every "
            "piece of copy for: unverifiable or superlative claims, medical/health claims, "
            "implied partnerships or sponsorships, and competitor references. Return JSON: "
            '"status" ("pass" | "warn" | "block"), "findings" (list of {text, issue, '
            'suggestion}), "reasoning".'
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        creative = ctx["creative"]
        return (
            f"Product category: {brief.product_category}. Markets: all regions.\n"
            f"Creative package to review:\n{json.dumps(creative, indent=1)}\n\n"
            "Review the headline, tagline and every channel copy variant."
        )

    _SEVERITY = {"pass": 0, "warn": 1, "block": 2}

    def validate(self, output: dict, ctx: dict) -> dict:
        """The rule screen is authoritative and always applies: merge its findings
        into whatever the model said, so a banned phrase can never pass just
        because the model overlooked it. Prompts request; validators enforce."""
        rules = self.fallback(ctx)
        output.setdefault("findings", [])
        seen = {f.get("text", "") + f.get("issue", "") for f in output["findings"]}
        output["findings"] += [
            f for f in rules["findings"]
            if f.get("text", "") + f.get("issue", "") not in seen
        ]
        if self._SEVERITY.get(rules["status"], 0) > self._SEVERITY.get(output.get("status"), 0):
            output["status"] = rules["status"]
        return output

    def fallback(self, ctx: dict) -> dict:
        brief = ctx["brief"]
        creative = ctx["creative"]
        banned = BANNED_PHRASES.get(brief.product_category, []) + BANNED_PHRASES["_all"]
        texts = [creative["headline"], creative["tagline"], *creative["channel_copy"].values()]
        findings = [
            {"text": t, "issue": f"contains restricted phrase '{p}'", "suggestion": "rephrase without the claim"}
            for t in texts for p in banned if p.lower() in t.lower()
        ]
        return {
            "status": "warn" if findings else "pass",
            "findings": findings,
            "reasoning": f"Deterministic screen against {len(banned)} restricted phrases "
                         f"for {brief.product_category}: {len(findings)} finding(s).",
        }
