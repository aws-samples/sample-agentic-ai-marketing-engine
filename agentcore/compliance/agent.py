# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Compliance agent, packaged for Amazon Bedrock AgentCore Runtime (Lab 4).

This is the SAME compliance logic the engine runs locally
(marketing_engine/agents/extras/compliance.py), wrapped in the AgentCore
Runtime entrypoint contract instead of the PipelineAgent one. Compare the two
files: the logic is identical, only the hosting changes. That is the point of
the lab - agents are code, runtimes are packaging.

Payload contract (what the engine's remote toggle sends):
    {"product_category": "...", "creative": {"headline": ..., "tagline": ...,
     "channel_copy": {...}}}
Response: {"status": "pass|warn|block", "findings": [...], "reasoning": "...",
           "runtime": "agentcore"}

Self-contained on purpose: deterministic rules always run; the model refinement
uses plain boto3 (no framework) so the deployment zip stays small and readable.
"""

from __future__ import annotations

import json
import os

import boto3
from bedrock_agentcore import BedrockAgentCoreApp

app = BedrockAgentCoreApp()

MODEL_ID = os.environ.get("MODEL_ID", "global.anthropic.claude-sonnet-5")
REGION = os.environ.get("ENGINE_REGION", "us-west-2")

# Category-level rules - keep in sync with the local agent (Lab 4 optional step:
# edit these, redeploy with `python scripts/deploy_agentcore.py compliance`,
# and re-run the engine with the agentcore option).
BANNED_PHRASES = {
    "skincare": ["cure", "cures", "treats", "clinically proven", "dermatologist approved"],
    "gaming_accessories": ["best in class", "beats", "better than"],
    "live_events": ["official partner", "sponsored by"],
    "_all": ["guaranteed", "risk-free", "#1", "no.1"],
}

SYSTEM = (
    "You are the Compliance agent reviewing ad creative before launch. Check every "
    "piece of copy for: unverifiable or superlative claims, medical/health claims, "
    "implied partnerships or sponsorships, and competitor references. Return JSON: "
    '"status" ("pass" | "warn" | "block"), "findings" (list of {text, issue, '
    'suggestion}), "reasoning".'
)


def screen_with_rules(category: str, creative: dict) -> dict:
    """Deterministic screen - always runs, so the agent never returns nothing."""
    banned = BANNED_PHRASES.get(category, []) + BANNED_PHRASES["_all"]
    texts = [creative.get("headline", ""), creative.get("tagline", ""),
             *creative.get("channel_copy", {}).values()]
    findings = [
        {"text": t, "issue": f"contains restricted phrase '{p}'",
         "suggestion": "rephrase without the claim"}
        for t in texts for p in banned if p.lower() in t.lower()
    ]
    return {
        "status": "warn" if findings else "pass",
        "findings": findings,
        "reasoning": f"Deterministic screen against {len(banned)} restricted phrases "
                     f"for {category}: {len(findings)} finding(s).",
    }


def refine_with_model(category: str, creative: dict) -> dict | None:
    """Ask the model for a deeper review; None on any failure (rules still stand)."""
    try:
        client = boto3.client("bedrock-runtime", region_name=REGION)
        resp = client.converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM}],
            messages=[{"role": "user", "content": [{"text": (
                f"Product category: {category}. Markets: all regions.\n"
                f"Creative package to review:\n{json.dumps(creative, indent=1)}\n\n"
                "Review the headline, tagline and every channel copy variant. "
                "Respond with a single valid JSON object and nothing else."
            )}]}],
            # No temperature: Claude 5 rejects the parameter as deprecated. 4096 output
            # tokens: a full review of three variants' copy did not fit in 1500 and the
            # truncated JSON silently fell back to the rule screen.
            inferenceConfig={"maxTokens": 4096},
        )
        # Claude 5 can return more than one content block (for example a reasoning
        # block before the answer), so gather every text block rather than taking [0].
        text = "".join(block.get("text", "") for block in resp["output"]["message"]["content"])
        return json.loads(text[text.index("{"): text.rindex("}") + 1])
    except Exception as exc:  # noqa: BLE001 - any failure means "use the deterministic answer"
        # Printed to the runtime's CloudWatch log group (Lab 4 step 4 tails it), so a
        # permissions or model problem is visible instead of silently degrading.
        print(f"model review skipped ({type(exc).__name__}): {exc}")
        return None


_SEVERITY = {"pass": 0, "warn": 1, "block": 2}


@app.entrypoint
def invoke(payload: dict) -> dict:
    category = payload.get("product_category", "_all")
    creative = payload.get("creative", {})

    # Rules are authoritative and ALWAYS apply - the model deepens the review,
    # it can never wave a banned phrase through. (Same principle as the Media
    # Buyer's validate(): prompts request, validators enforce.)
    result = screen_with_rules(category, creative)
    model = refine_with_model(category, creative)
    if model:
        seen = {f.get("text", "") + f.get("issue", "") for f in result["findings"]}
        result["findings"] += [
            f for f in model.get("findings", [])
            if f.get("text", "") + f.get("issue", "") not in seen
        ]
        if _SEVERITY.get(model.get("status"), 0) > _SEVERITY.get(result["status"], 0):
            result["status"] = model["status"]
        result["reasoning"] = (
            f"{model.get('reasoning', '')} Rule screen ran alongside the model review: "
            f"{result['reasoning']}"
        ).strip()

    result["runtime"] = "agentcore"
    return result


if __name__ == "__main__":
    app.run()
