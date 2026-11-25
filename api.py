#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""FastAPI backend for the Marketing Engine UI.

    uvicorn api:app --port 8080              # serves API + built frontend
    ENGINE_OFFLINE=1 uvicorn api:app ...     # deterministic, no AWS

Same engine as the CLI (run_engine.py / run_optimizer.py) -- this is a thin
HTTP skin: background pipeline runs with polled status, and a stateful
optimizer session for the HITL loop.
"""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from marketing_engine import dsp_gateway, models
from marketing_engine.activation import ActivationResult
from marketing_engine.agents import CreativeAgent, OptimizerAgent
from marketing_engine.agents.activation import ActivationAgent
from marketing_engine.agents import extras as extra_agents_registry
from marketing_engine.brief import PRESETS, CampaignBrief, Constraints
from marketing_engine.creative_image import generate_creative_image
from marketing_engine.pipeline import run_pipeline
from marketing_engine.simulator import PerformanceSimulator

OFFLINE = bool(os.environ.get("ENGINE_OFFLINE"))
app = FastAPI(title="Agentic AI Marketing Engine API")

RUNS: dict[str, dict[str, Any]] = {}
OPT_SESSIONS: dict[str, dict[str, Any]] = {}


# --------------------------------------------------------------------- schemas
class RunRequest(BaseModel):
    # Extra fields are kept, not rejected: a constraint added to brief.Constraints in a
    # lab (Track A: max_search_share) travels from a new sidebar control straight into
    # the brief without an edit to this file (api.py is not watched by --reload).
    model_config = ConfigDict(extra="allow")

    preset: str = "lumina-skincare"
    brand_name: str | None = None
    product_category: str | None = None
    description: str | None = None
    objective: str = "brand_awareness"
    total_budget_usd: int = 100_000
    duration_weeks: int = 8   # long enough for the Optimizer loop to show fatigue compounding
    channels: list[str] = ["Social", "Video", "Search", "Display"]
    max_channel_share: float = 0.40
    min_video_share: float = 0.20
    require_retargeting: bool = True
    style: str = "minimalist"
    tone: str = "conversational"
    direction: str = ""
    generate_image: bool = True  # default ON: the creative image is half the demo
    # Default ON: the run ends with the Activation agent launching (inactive) on the DSP.
    # Off for the Track A constraint experiments: faster, and no DSP campaign per run.
    activate: bool = True
    # Extra agents (Lab 3): ids from GET /api/extras, e.g. ["compliance", "localization:ja-JP"]
    extras: list[str] = []


class OptimizerStart(BaseModel):
    run_id: str
    budget_shift_trigger: float = 0.20
    pause_channel_trigger: float = 0.50
    max_proposals_per_week: int = 1
    optimization_focus: str = "balanced"


DecisionReasonCode = Literal[
    "performance_below_forecast",
    "destination_outperforming",
    "budget_shift_too_large",
    "insufficient_evidence",
    "risk_of_waiting",
]


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    reason_code: DecisionReasonCode | None = None


class RegenCreative(BaseModel):
    style: str = "minimalist"
    tone: str = "conversational"
    direction: str = ""
    regenerate_image: bool = False   # default off: keep the existing image, only refresh copy
    selected_variant: int = 0        # the card the user picked: its image prompt drives the new picture


class ActivationUpdate(BaseModel):
    selected_variant: int = 0        # index into the Creative agent's variants (names the creative)


class SimAllocation(BaseModel):
    """One channel's what-if allocation for the simulator endpoint."""
    channel: str
    budget_usd: float


class SimRequest(BaseModel):
    allocations: list[SimAllocation]


def _category_slug(text: str) -> str:
    """Free-text category -> stable snake_case slug ("Pet Supplies" -> "pet_supplies")."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "_".join(words)


def _brief_from(req: RunRequest) -> CampaignBrief:
    # Custom path: the category is free text; the engine classifies the topic and
    # synthesizes matching context data (see marketing_engine/custom_topic.py).
    # If the category is left blank, derive a slug from the description.
    identity = PRESETS.get(req.preset) or {
        "brand_name": req.brand_name or "Custom Brand",
        "product_category": _category_slug(req.product_category or "")
        or _category_slug(" ".join((req.description or "custom topic").split()[:3])),
        "description": req.description or "Custom campaign",
    }
    # Every request field that Constraints declares becomes a constraint, so a field
    # added to Constraints (and sent by the UI) is enforced with no change here.
    # Constraints validates each value (Field bounds), the rest of the request is ignored.
    constraint_values = {
        k: v for k, v in req.model_dump().items() if k in Constraints.model_fields
    }
    return CampaignBrief(
        preset=req.preset, objective=req.objective,
        total_budget_usd=req.total_budget_usd, duration_weeks=req.duration_weeks,
        channels=req.channels,
        constraints=Constraints(**constraint_values),
        **identity,
    )


def _brief_from_dict(brief_dict: dict) -> CampaignBrief:
    """Rehydrate a stored brief for regen endpoints. Bypasses PRESETS lookup so
    custom-topic runs keep their identity."""
    return CampaignBrief(
        preset=brief_dict["preset"],
        brand_name=brief_dict["brand_name"],
        product_category=brief_dict["product_category"],
        description=brief_dict["description"],
        objective=brief_dict.get("objective", "brand_awareness"),
        total_budget_usd=brief_dict["total_budget_usd"],
        duration_weeks=brief_dict["duration_weeks"],
        channels=brief_dict["channels"],
        constraints=Constraints(**brief_dict.get("constraints", {})),
    )


# ------------------------------------------------------------------ endpoints
@app.get("/api/presets")
def presets():
    return [{"slug": s, **p} for s, p in PRESETS.items()]


@app.get("/api/extras")
def list_extras():
    """Catalog of extra agents, freshly discovered from agents/extras/ (Lab 3:
    a file dropped in that folder shows up here on the next request)."""
    return extra_agents_registry.describe()


@app.post("/api/run")
def start_run(req: RunRequest):
    run_id = uuid.uuid4().hex[:12]
    RUNS[run_id] = {"status": "running", "stages": [], "result": None,
                    "image": None, "started": time.time(), "request": req.model_dump()}

    def on_stage(name: str, trace):
        entry: dict[str, Any] = {"stage": name, "ts": round(time.time() - RUNS[run_id]["started"], 1)}
        if name.startswith("dsp:"):
            entry.update(status="done", detail=trace)
        elif trace is None:
            entry["status"] = "started"
        elif isinstance(trace, ActivationResult):
            # Simulated activation (no DSP tools in this account): no agent reasoning.
            entry.update(status="done", detail={"mode": trace.mode, "status": trace.status,
                                                "steps": str(len(trace.steps))})
        else:
            # Include reasoning + source per stage so the UI can typewrite each
            # agent's thoughts as the pipeline runs (streaming reasoning feature).
            entry.update(
                status="done",
                source=trace.source,
                duration_s=trace.duration_s,
                reasoning=trace.reasoning,
                fallback_reason=trace.fallback_reason,
            )
        RUNS[run_id]["stages"].append(entry)

    def work():
        try:
            extras = [extra_agents_registry.from_cli_spec(s) for s in req.extras]
            # The image is rendered inside the pipeline, before activation, so the
            # DSP creative and the Creative tab share one picture.
            image_out = str(Path("out") / f"creative-{run_id}.png") \
                if req.generate_image and not OFFLINE else None
            result = run_pipeline(
                _brief_from(req), offline=OFFLINE, creative_style=req.style,
                creative_tone=req.tone, creative_direction=req.direction, activate=req.activate,
                extra_agents=extras, on_stage=on_stage, image_out=image_out, run_id=run_id)
            payload = {
                "brief": result.brief.model_dump(),
                "agents": {t.agent: {"output": t.output, "source": t.source,
                                     "duration_s": t.duration_s, "reasoning": t.reasoning,
                                     "fallback_reason": t.fallback_reason}
                           for t in result.traces},
                "activation": result.activation.__dict__ if result.activation else None,
                "duration_s": result.duration_s,
            }
            RUNS[run_id]["image"] = result.image_path
            RUNS[run_id]["dsp_image"] = result.dsp_image_path
            if result.image_error:
                payload["image_error"] = result.image_error
            RUNS[run_id].update(status="done", result=payload)
        except Exception as exc:  # noqa: BLE001
            RUNS[run_id].update(status="error", error=str(exc))

    threading.Thread(target=work, daemon=True).start()
    return {"run_id": run_id}


@app.get("/api/run/{run_id}")
def run_status(run_id: str):
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "unknown run")
    return {k: run[k] for k in ("status", "stages", "result") if k in run} | \
           {"has_image": bool(run.get("image")), "error": run.get("error"),
            "image_version": run.get("image_version", 0),
            "has_dsp_image": bool(run.get("dsp_image"))}


@app.get("/api/run/{run_id}/image")
def run_image(run_id: str):
    run = RUNS.get(run_id)
    if not run or not run.get("image"):
        raise HTTPException(404, "no image for this run")
    return FileResponse(run["image"], media_type="image/png")


@app.get("/api/run/{run_id}/dsp-image")
def run_dsp_image(run_id: str):
    """The composed ad unit exactly as it was uploaded to the DSP (copy and brand badge
    baked in), so the Creative tab can show what the viewer sees in the DSP console."""
    run = RUNS.get(run_id)
    path = run.get("dsp_image") if run else None
    if not path or not Path(path).exists():
        raise HTTPException(404, "no DSP creative has been uploaded for this run")
    media = "image/jpeg" if path.lower().endswith((".jpg", ".jpeg")) else "image/png"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "no-store"})


@app.post("/api/run/{run_id}/regen/creative")
def regen_creative(run_id: str, req: RegenCreative):
    """Rerun just the Creative agent (all 3 variants) with new style/tone/direction.

    Keeps the existing image by default (fast iteration on copy is the primary
    lever users touch). Set regenerate_image=True to spend another SD3.5
    call for a fresh visual: it is rendered from the image prompt of the variant
    the user has picked (selected_variant), not always the first one.
    """
    run = RUNS.get(run_id)
    if not run or run.get("status") != "done":
        raise HTTPException(400, "run not found or not finished")
    result = run["result"]

    # Rebuild the pipeline context so the Creative agent has everything upstream.
    ctx = {
        "brief": _brief_from_dict(result["brief"]),
        "planner": result["agents"]["planner"]["output"],
        "media_buyer": result["agents"]["media_buyer"]["output"],
    }
    agent = CreativeAgent(style=req.style, tone=req.tone, direction=req.direction,
                          selected_variant=req.selected_variant,
                          previous=result["agents"]["creative"]["output"])
    trace = agent.run(ctx, offline=OFFLINE)

    # Patch the stored result so subsequent /api/run/{id} GETs reflect the change.
    result["agents"]["creative"] = {
        "output": trace.output,
        "source": trace.source,
        "duration_s": trace.duration_s,
        "reasoning": trace.reasoning,
        "fallback_reason": trace.fallback_reason,
    }
    # Record the rerun as a fresh Creative stage so "Agent thoughts" shows the new reasoning.
    run["stages"].append({
        "stage": "creative", "status": "done",
        "ts": round(time.time() - run["started"], 1),
        "source": trace.source, "duration_s": trace.duration_s,
        "reasoning": trace.reasoning, "fallback_reason": trace.fallback_reason,
    })

    # Optionally regenerate the image (spend another SD3.5 call).
    if req.regenerate_image and not OFFLINE:
        try:
            out = Path("out") / f"creative-{run_id}-{int(time.time())}.png"
            run["image"] = generate_creative_image(trace.output, out)
            # Bump the version so the frontend cache-buster fetches the new bytes
            # and the "Update DSP creative" button knows the DSP is behind.
            run["image_version"] = run.get("image_version", 0) + 1
            result.pop("image_error", None)
        except models.ModelUnavailable as exc:
            result["image_error"] = str(exc)

    return {
        "creative": result["agents"]["creative"],
        "has_image": bool(run.get("image")),
        "image_version": run.get("image_version", 0),
        "image_error": result.get("image_error"),
    }


@app.post("/api/run/{run_id}/activation/update")
def update_activation(run_id: str, req: ActivationUpdate):
    """Rebuild the DSP creative from the run's current image (after a regenerate).

    Runs the Activation agent in update mode: it crops the current image, then uses
    the DSP tools to attach a new creative to the existing ad group and retire the
    previous one. Also fills in the creative for a run whose first activation had
    no image."""
    run = RUNS.get(run_id)
    if not run or run.get("status") != "done":
        raise HTTPException(400, "run not found or not finished")
    result = run["result"]
    activation = result.get("activation")
    if not activation or activation.get("mode") != "live" or not activation.get("ad_group_id"):
        raise HTTPException(400, "no live DSP ad group for this run to update")
    if not run.get("image"):
        raise HTTPException(400, "no creative image yet: regenerate the image first")
    version = run.get("image_version", 0)
    creative = result["agents"]["creative"]["output"]
    variants = creative.get("variants") or [creative]
    pick = req.selected_variant if 0 <= req.selected_variant < len(variants) else 0
    variant = variants[pick]
    angle_id = str(variant.get("angle_id") or f"variant{pick + 1}").lower()
    same_image = activation.get("image_version", -1) >= version
    same_variant = (activation.get("creative_variant") or "") == angle_id
    if same_image and same_variant:
        raise HTTPException(409, "the DSP creative already uses the current image and variant")
    if not dsp_gateway.configured():
        raise HTTPException(400, "the DSP tools gateway is not configured in this account")

    brief = _brief_from_dict(result["brief"])
    ctx = {"brief": brief, "creative": creative,
           "media_buyer": result["agents"]["media_buyer"]["output"],
           "_run_id": run_id, "_selected_variant": pick}
    agent = ActivationAgent("update", existing=activation, image_version=version)
    try:
        ctx["_dsp_image"] = dsp_gateway.stage_creative(
            run["image"], creative.get("image_aspect"), run_id, version,
            variant=variant, brand_name=brief.brand_name, brand_slug=brief.brand_slug,
            palette=creative.get("palette") or [], stamp=agent.stamp)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"could not prepare the DSP image: {exc}") from exc

    trace = agent.run(ctx, offline=OFFLINE)
    result["activation"] = trace.output["activation"]
    if trace.output["activation"].get("status") == "CREATED_INACTIVE":
        run["dsp_image"] = ctx["_dsp_image"]["path"]
    run["stages"].append({
        "stage": "activation", "status": "done", "ts": round(time.time() - run["started"], 1),
        "source": trace.source, "duration_s": trace.duration_s,
        "reasoning": trace.reasoning, "fallback_reason": trace.fallback_reason,
    })
    return {**result["activation"], "reasoning": trace.reasoning, "source": trace.source}


@app.post("/api/optimizer/start")
def optimizer_start(req: OptimizerStart):
    run = RUNS.get(req.run_id)
    if not run or run["status"] != "done":
        raise HTTPException(400, "run not found or not finished")
    result = run["result"]
    brief = result["brief"]
    sid = uuid.uuid4().hex[:12]
    sim = PerformanceSimulator(
        f"{brief['brand_name']}:{brief['preset']}",
        result["agents"]["media_buyer"]["output"]["allocations"],
        float(result["agents"]["planner"]["output"]["kpi_targets"]["roas"]),
        weeks=brief["duration_weeks"])
    OPT_SESSIONS[sid] = {
        "sim": sim, "week": 1, "max_weeks": brief["duration_weeks"], "log": [],
        "optimizer": OptimizerAgent(req.model_dump()), "pending": None,
        # Stash a snapshot of what we need for the what-if simulator endpoint.
        "campaign_key": f"{brief['brand_name']}:{brief['preset']}",
        "baseline_roas": float(result["agents"]["planner"]["output"]["kpi_targets"]["roas"]),
        "current_allocations": [dict(a) for a in
                                result["agents"]["media_buyer"]["output"]["allocations"]],
    }
    return {"session_id": sid, "weeks": brief["duration_weeks"]}


@app.get("/api/optimizer/{sid}")
def optimizer_state(sid: str):
    s = OPT_SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "unknown session")
    if s["week"] > s["max_weeks"]:
        return {"finished": True, "week": s["week"], "log": s["log"],
                "current_allocations": s["current_allocations"],
                "baseline_roas": s["baseline_roas"], "weeks": s["max_weeks"]}
    if s.get("perf_week") != s["week"]:
        s["perf"] = s["sim"].week(s["week"])
        s["perf_week"] = s["week"]
        s["pending"] = s["optimizer"].propose(s["week"], s["perf"], offline=OFFLINE)
    return {
        "finished": False, "week": s["week"], "log": s["log"],
        "performance": [p.__dict__ for p in sorted(s["perf"], key=lambda p: p.delta_pct)],
        "proposal": s["pending"][0] if s["pending"] else None,
        "current_allocations": s["current_allocations"],
        "baseline_roas": s["baseline_roas"],
        "weeks": s["max_weeks"],
    }


@app.post("/api/optimizer/{sid}/decision")
def optimizer_decision(sid: str, d: Decision):
    s = OPT_SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "unknown session")
    prop = (s["pending"] or [None])[0]
    if prop and not d.reason_code:
        raise HTTPException(400, "select a reason before approving or rejecting a proposal")
    if prop and d.decision == "approve":
        s["sim"].apply_action(prop)
        s["log"].append({
            "week": s["week"], "decision": "approved", "proposal": prop,
            "reason_code": d.reason_code,
        })
        # Also update the "current allocations" snapshot for the what-if view.
        s["current_allocations"] = _apply_action_to_snapshot(s["current_allocations"], prop)
    elif prop:
        s["log"].append({
            "week": s["week"], "decision": "rejected", "proposal": prop,
            "reason_code": d.reason_code,
        })
    else:
        s["log"].append({"week": s["week"], "decision": "no_proposal", "proposal": None})
    s["week"] += 1
    s["pending"] = None
    return optimizer_state(sid)


def _apply_action_to_snapshot(allocations: list[dict], action: dict) -> list[dict]:
    """Mirror simulator.apply_action() against the snapshot list-of-dicts."""
    allocs = {a["channel"]: dict(a) for a in allocations}
    if action["type"] == "budget_shift":
        amt = action["amount_usd"]
        src, dst = action["from_channel"], action["to_channel"]
        allocs[src]["budget_usd"] = max(0.0, allocs[src]["budget_usd"] - amt)
        allocs[dst]["budget_usd"] = allocs[dst]["budget_usd"] + amt
    elif action["type"] == "pause_channel":
        paused = action["channel"]
        freed = allocs.pop(paused, {"budget_usd": 0.0})["budget_usd"]
        if allocs:
            per = freed / len(allocs)
            for a in allocs.values():
                a["budget_usd"] += per
    total = sum(a["budget_usd"] for a in allocs.values()) or 1.0
    for a in allocs.values():
        a["share"] = round(a["budget_usd"] / total, 4)
    return list(allocs.values())


@app.post("/api/optimizer/{sid}/simulate")
def optimizer_simulate(sid: str, req: SimRequest):
    """What-if: project a hypothetical allocation forward without mutating state.

    Runs a throwaway PerformanceSimulator seeded with the same campaign key and
    baseline ROAS as the session, iterates every week, and returns the aggregate
    forecast + weekly breakdown. Zero AI calls, entirely deterministic.
    """
    s = OPT_SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "unknown session")

    # Build allocations shaped like the simulator expects.
    total = sum(a.budget_usd for a in req.allocations) or 1.0
    allocations = [
        {"channel": a.channel, "budget_usd": max(a.budget_usd, 0.0),
         "share": round(max(a.budget_usd, 0.0) / total, 4)}
        for a in req.allocations
    ]
    if not allocations:
        raise HTTPException(400, "at least one allocation required")

    weeks = s["max_weeks"]
    scratch = PerformanceSimulator(
        s["campaign_key"], allocations, s["baseline_roas"], weeks=weeks)
    weekly = [scratch.week(w) for w in range(1, weeks + 1)]

    # Aggregate: sum forecast + actual across all channel-weeks.
    total_forecast = sum(p.forecast_usd for wk in weekly for p in wk)
    total_actual = sum(p.actual_usd for wk in weekly for p in wk)
    projected_roas = round(total_actual / (total or 1.0), 2)
    projected_revenue = round(total_actual, 2)
    delta_pct = round((total_actual - total_forecast) / (total_forecast or 1.0) * 100, 1)

    return {
        "projected_roas": projected_roas,
        "projected_revenue_usd": projected_revenue,
        "delta_vs_forecast_pct": delta_pct,
        "weeks": weeks,
        "allocations": allocations,
        "by_channel": [
            {
                "channel": ch,
                "budget_usd": next(a["budget_usd"] for a in allocations if a["channel"] == ch),
                "total_revenue_usd": round(
                    sum(p.actual_usd for wk in weekly for p in wk if p.channel == ch), 2),
                "avg_roas": round(
                    sum(p.roas for wk in weekly for p in wk if p.channel == ch) / weeks, 2),
            }
            for ch in {p.channel for wk in weekly for p in wk}
        ],
    }


# Serve the built frontend (frontend/dist) at the root, demo-devServer style.
_dist = Path(__file__).parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="ui")
