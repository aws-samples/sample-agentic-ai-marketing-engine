# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Media Buyer Agent (step 2): budget allocation across channels, subject to the
user's hard constraints. The validate() step enforces constraints even when
the model gets creative -- the engine's miniature 'output verifier'."""

from __future__ import annotations

import json

from ..data_store import store
from .base import PipelineAgent


def fit_shares(proposed: dict[str, float], caps: dict[str, float],
               floors: dict[str, float] | None = None) -> dict[str, float]:
    """Make the proposed shares sum to 1 with every channel inside [floor, cap].

    Water-filling: any channel that would exceed its cap is pinned AT the cap, any
    channel that would fall under its floor is pinned AT the floor, and the rest of
    the budget is re-spread in proportion over the channels still free to move.
    Repeat until nothing moves (each pass pins at least one channel, so it always
    ends). Unlike "cap, then renormalize", this never drifts back over a limit: a
    skewed proposal lands exactly on the cap, not a point or two above it.

    If the rules cannot all hold at once (two channels and a 40% cap, say), the
    pinned shares are scaled to sum to 1 and the Guardrails panel shows which rule
    gave way.
    """
    floors = floors or {}
    pinned: dict[str, float] = {}
    free = dict(proposed)
    while free:
        remaining = 1.0 - sum(pinned.values())
        weight = sum(free.values())
        if remaining <= 0 or weight <= 0:
            break
        trial = {ch: w / weight * remaining for ch, w in free.items()}
        moved = {ch: caps[ch] for ch, s in trial.items() if ch in caps and s > caps[ch] + 1e-9}
        if not moved:
            moved = {ch: floors[ch] for ch, s in trial.items() if ch in floors and s < floors[ch] - 1e-9}
        if not moved:
            pinned.update(trial)
            break
        pinned.update(moved)
        for ch in moved:
            free.pop(ch)
    for ch in free:                 # only reached when the floors alone use the whole budget
        pinned.setdefault(ch, 0.0)
    total = sum(pinned.values())
    if abs(total - 1.0) > 1e-6:     # infeasible rules: scale, and let the Guardrails panel tell
        pinned = {ch: s / total for ch, s in pinned.items()}
    return pinned


class MediaBuyerAgent(PipelineAgent):
    name = "media_buyer"

    def system_prompt(self) -> str:
        return (
            "You are the Media Buyer agent. You allocate a campaign budget across the "
            "selected channels using historical per-channel performance for the target "
            "segment, while STRICTLY respecting every constraint given. Return JSON with "
            'keys: "allocations" (list of {channel, share, budget_usd, rationale}), '
            '"reasoning" (how constraints and data shaped the split). Shares must sum to 1.0.'
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        top_segment = ctx["planner"]["segments"][0]["age_group"]
        perf = store().channel_performance(brief.product_category, top_segment)
        perf = [p for p in perf if p["channel"] in brief.channels]
        ctx["_channel_stats"] = perf
        cons = brief.constraints
        return (
            f"Budget: ${brief.total_budget_usd:,} across channels {brief.channels} "
            f"targeting segment {top_segment}.\n"
            f"Constraints: max share per channel {cons.max_channel_share:.0%}; "
            f"minimum Video share {cons.min_video_share:.0%}; "
            f"retargeting line item required: {cons.require_retargeting}.\n\n"
            f"Historical per-channel performance for this category+segment:\n"
            f"{json.dumps(perf, indent=1)}\n\n"
            "Allocate the full budget. Explain each channel's share."
        )

    def fallback(self, ctx: dict) -> dict:
        brief = ctx["brief"]
        perf = ctx.get("_channel_stats")
        if perf is None:  # offline mode: build_prompt never ran, compute stats here
            top_segment = ctx["planner"]["segments"][0]["age_group"]
            perf = [
                p for p in store().channel_performance(brief.product_category, top_segment)
                if p["channel"] in brief.channels
            ]
        roas = {p["channel"]: p["avg_roas"] for p in perf}
        shares = {ch: roas.get(ch, 1.0) for ch in brief.channels}
        total = sum(shares.values())
        allocations = [
            {"channel": ch, "share": w / total, "rationale": f"proportional to historical ROAS {roas.get(ch, 'n/a')}"}
            for ch, w in shares.items()
        ]
        return {
            "allocations": allocations,
            "reasoning": "Deterministic allocation proportional to historical channel ROAS, "
                         "then clamped to the campaign constraints.",
        }

    # --- hard business rules: applied to BOTH model and fallback output ------------
    def validate(self, output: dict, ctx: dict) -> dict:
        brief = ctx["brief"]
        cons = brief.constraints
        allocs = {a["channel"]: max(float(a.get("share", 0)), 0.01) for a in output.get("allocations", [])}
        for ch in brief.channels:            # every selected channel gets something
            allocs.setdefault(ch, 0.01)
        allocs = {ch: s for ch, s in allocs.items() if ch in brief.channels}

        # Per-channel ceilings, plus the Video floor. A new constraint type (Track A's
        # extension) is one more line here, e.g. a tighter cap on a single channel.
        caps = {ch: cons.max_channel_share for ch in allocs}
        floors = {}
        if cons.min_video_share and "Video" in allocs:
            floors["Video"] = cons.min_video_share
        allocs = {ch: round(s, 4) for ch, s in fit_shares(allocs, caps, floors).items()}

        rationale = {a["channel"]: a.get("rationale", "") for a in output.get("allocations", [])}
        output["allocations"] = [
            {
                "channel": ch,
                "share": share,
                "budget_usd": round(brief.total_budget_usd * share, 2),
                "rationale": rationale.get(ch, "added to satisfy channel selection"),
                "retargeting_line_item": bool(cons.require_retargeting and ch == "Search"),
            }
            for ch, share in sorted(allocs.items(), key=lambda kv: -kv[1])
        ]
        return output
