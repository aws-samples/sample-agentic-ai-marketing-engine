# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Activation: shared result type, engine -> DSP translation maps, offline simulation.

Live activation is the Activation agent (agents/activation.py): a Strands agent
whose only tools are DSP tools served over MCP by AgentCore Gateway
(dsp_gateway.py). The engine itself never calls the DSP and never holds DSP
credentials.

When no DSP tools gateway is configured (or the engine runs with
ENGINE_OFFLINE=1), the pipeline uses SimulatedDSP below instead: deterministic
fake IDs, no network. Activation is just a tool call: another ad platform is
another set of tools behind the same agent contract.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field

# --- Engine -> DSP translation maps -----------------------------------------------
OBJECTIVE_TO_KPI = {
    "brand_awareness": "REACH", "product_launch": "REACH", "event_promotion": "REACH",
    "loyalty": "REACH", "conversions": "COST_PER_ACTION", "retargeting": "RETURN_ON_AD_SPEND",
}


def generated_category_id(product_category: str) -> str:
    """A stand-in product-category id, generated from the engine's category the same
    way SimulatedDSP generates its ids. The Activation agent's no-model fallback uses
    it only when the DSP's own category search finds nothing."""
    # sha256: not a security control, just no reason to teach a deprecated hash.
    return f"cate-{hashlib.sha256(f'category:{product_category}'.encode()).hexdigest()[:10]}"


@dataclass
class ActivationResult:
    dsp_campaign_id: str
    status: str
    steps: list[dict] = field(default_factory=list)
    # "live" (a DSP through the MCP tools) or "simulated" (in-process).
    mode: str = "simulated"
    # Live DSP only: what an update needs to swap the creative later.
    ad_group_id: str = ""
    creative_id: str = ""
    image_version: int = -1      # run image version the creative was built from; -1 = none
    creative_variant: str = ""   # angle id of the variant baked into the DSP creative
    creative_name: str = ""      # the name the DSP shows for that creative


class SimulatedDSP:
    """In-process stand-in for the DSP tools: same step names, deterministic IDs."""

    def __init__(self, latency: float = 0.4):
        self.latency = latency

    def activate(self, brief, plan: dict, creative: dict, on_step=None, *,
                 has_image: bool = False) -> ActivationResult:
        steps = []

        def do(step: str, seed: str) -> str:
            time.sleep(self.latency)
            # sha256: not a security control, just no reason to teach a deprecated hash.
            sid = f"{step[:4]}-{hashlib.sha256(f'{step}:{seed}'.encode()).hexdigest()[:10]}"
            entry = {"step": step, "status": "OK", "id": sid}
            steps.append(entry)
            if on_step:
                on_step(step, entry)
            return sid

        seed = f"{brief.brand_name}:{brief.objective}:{brief.total_budget_usd}"
        campaign_id = do("create-campaign", seed)
        do("create-ad-group", campaign_id)
        if has_image:
            for step in ("upload-asset", "create-creative", "ad-experience", "associate"):
                do(step, f"{campaign_id}:{creative.get('headline', '')}")
        return ActivationResult(campaign_id, "SIMULATED", steps, "simulated")
