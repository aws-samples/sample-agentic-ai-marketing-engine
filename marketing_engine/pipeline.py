# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""The deterministic pipeline: Planner -> Media Buyer -> (Analyst || Creative) -> image -> Activation.

Sequencing is fixed on purpose: the workflow mirrors how
campaigns actually get made. An LLM-routed orchestrator is an alternative pattern
with its own trade-offs, not something this engine needs.
"""

from __future__ import annotations

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import dsp_gateway
from .activation import ActivationResult, SimulatedDSP
from .agents import AgentTrace, AnalystAgent, CreativeAgent, MediaBuyerAgent, PlannerAgent
from .agents.activation import ActivationAgent
from .brief import CampaignBrief
from .creative_image import generate_creative_image
from .models import ModelUnavailable
from .custom_topic import ensure_category_data, has_history

OUT_DIR = Path(__file__).resolve().parent.parent / "out"


@dataclass
class PipelineResult:
    brief: CampaignBrief
    traces: list[AgentTrace] = field(default_factory=list)
    activation: ActivationResult | None = None
    duration_s: float = 0.0
    image_path: str | None = None    # the run's creative image (UI + DSP use the same file)
    image_error: str | None = None   # why there is no image, when generation was requested
    dsp_image_path: str | None = None  # the composed ad unit that was uploaded to the DSP

    def trace(self, agent: str) -> AgentTrace:
        return next(t for t in self.traces if t.agent == agent)

    def save(self) -> Path:
        OUT_DIR.mkdir(exist_ok=True)
        path = OUT_DIR / f"run-{int(time.time())}.json"
        path.write_text(json.dumps({
            "brief": self.brief.model_dump(),
            "agents": [t.__dict__ for t in self.traces],
            "activation": self.activation.__dict__ if self.activation else None,
            "duration_s": self.duration_s,
        }, indent=2, default=str))
        return path


def run_pipeline(
    brief: CampaignBrief,
    *,
    offline: bool = False,
    creative_style: str = "minimalist",
    creative_tone: str = "conversational",
    creative_direction: str = "",
    activate: bool = True,
    extra_agents: list | None = None,
    on_stage=None,
    image_out: str | None = None,
    run_id: str | None = None,
) -> PipelineResult:
    """Run the whole engine. on_stage(name, trace_or_none) is the progress callback.

    image_out: where to render the creative image. When set (and not offline), the
    image is generated after the Creative agent and BEFORE activation, so the DSP
    creative is built from the same picture the Creative tab shows.
    run_id: scopes the DSP tools' idempotency keys (one campaign per run)."""
    started = time.time()
    result = PipelineResult(brief=brief)
    ctx: dict = {"brief": brief, "_run_id": run_id or uuid.uuid4().hex[:12]}

    # 0: custom topics only - synthesize grounding data for unknown categories
    # (Nova 2 Lite priors expanded by code; falls back to the nearest preset).
    # Presets already have real historical rows and skip this stage entirely.
    if not has_history(brief.product_category):
        if on_stage:
            on_stage("data_synthesis", None)
        synth = ensure_category_data(brief, offline=offline)
        trace = AgentTrace(
            agent="data_synthesis", source=synth["source"], model_id=synth.get("model_id", ""),
            duration_s=synth["duration_s"], output=synth,
            reasoning=synth.get("rationale") or "synthesized context data for a custom topic",
        )
        result.traces.append(trace)
        if on_stage:
            on_stage("data_synthesis", trace)

    def stage(agent) -> AgentTrace:
        if on_stage:
            on_stage(agent.name, None)
        trace = agent.run(ctx, offline=offline)
        ctx[agent.name] = trace.output
        result.traces.append(trace)
        if on_stage:
            on_stage(agent.name, trace)
        return trace

    # 1-2: strictly sequential (Media Buyer consumes Planner output)
    stage(PlannerAgent())
    stage(MediaBuyerAgent())

    # 3a || 3b: independent, so run in parallel (capped at 2 workers to go easy on request quotas)
    creative = CreativeAgent(style=creative_style, tone=creative_tone, direction=creative_direction)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(stage, AnalystAgent()), pool.submit(stage, creative)]
        for f in futures:
            f.result()

    # 3c: any extra agents wired in (Lab 3 stretch) run pre-activation, in order
    for agent in extra_agents or []:
        stage(agent)

    # 3d: render the Creative agent's image prompt once (Stable Diffusion 3.5).
    if image_out and not offline:
        try:
            result.image_path = generate_creative_image(ctx["creative"], image_out)
        except ModelUnavailable as exc:
            result.image_error = str(exc)

    # 4: activation. Live: the Activation agent drives the DSP tools over MCP
    # (AgentCore Gateway). Without a DSP tools gateway, or offline, an
    # in-process simulation stands in so the run still completes.
    if activate:
        on_step = (lambda s, r: on_stage(f"dsp:{s}", r)) if on_stage else None
        if dsp_gateway.configured() and not offline:
            agent = ActivationAgent(on_step=on_step)
            if result.image_path:
                try:  # compose the ad unit (first variant's copy + brand badge) and hand it over by S3 reference
                    creative = ctx["creative"]
                    variants = creative.get("variants") or [creative]
                    ctx["_dsp_image"] = dsp_gateway.stage_creative(
                        result.image_path, creative.get("image_aspect"), ctx["_run_id"], 0,
                        variant=variants[0], brand_name=brief.brand_name, brand_slug=brief.brand_slug,
                        palette=creative.get("palette") or [], stamp=agent.stamp)
                    result.dsp_image_path = ctx["_dsp_image"]["path"]
                except Exception as exc:  # noqa: BLE001 - no image: the agent skips the creative
                    ctx["_image_error"] = f"could not prepare the DSP image: {exc}"
            else:
                ctx["_image_error"] = result.image_error
            trace = stage(agent)
            result.activation = ActivationResult(**trace.output["activation"])
        else:
            if on_stage:
                on_stage("activation", None)
            plan = {**ctx["media_buyer"], "segments": ctx["planner"]["segments"]}
            result.activation = SimulatedDSP().activate(
                brief, plan, ctx["creative"], on_step=on_step, has_image=bool(result.image_path))
            if on_stage:
                on_stage("activation", result.activation)

    result.duration_s = round(time.time() - started, 2)
    return result
