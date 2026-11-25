# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Planner Agent (step 1): audience analysis and segment ranking, grounded in
historical performance stats for the campaign's product category."""

from __future__ import annotations

import json

from ..data_store import store
from .base import PipelineAgent


class PlannerAgent(PipelineAgent):
    name = "planner"

    def system_prompt(self) -> str:
        return (
            "You are the Planner agent in a marketing campaign engine. You analyze "
            "historical campaign data to rank audience segments and set KPI targets. "
            "You only use the statistics provided; you never invent data. Return JSON "
            'with keys: "segments" (ranked list of {age_group, rationale, expected_roas}), '
            '"kpi_targets" ({roas, ctr, conversions}), "reasoning" (3-5 sentences on how '
            "the historical data drove your ranking)."
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        segs = store().segment_performance(brief.product_category)
        cat = store().category_stats(brief.product_category)
        ctx["_segment_stats"] = segs  # stash for fallback + display
        return (
            f"Campaign brief: {brief.brand_name} — {brief.description}. "
            f"Objective: {brief.objective}. Budget ${brief.total_budget_usd:,}, "
            f"{brief.duration_weeks} weeks, channels {brief.channels}.\n\n"
            f"Category-level stats ({brief.product_category}): {json.dumps(cat)}\n"
            f"Historical performance by audience segment:\n{json.dumps(segs, indent=1)}\n\n"
            "Rank the top 3 audience segments for this campaign and set realistic KPI targets."
        )

    def fallback(self, ctx: dict) -> dict:
        brief = ctx["brief"]
        segs = ctx.get("_segment_stats") or store().segment_performance(brief.product_category)
        cat = store().category_stats(brief.product_category)
        top = segs[:3]
        return {
            "segments": [
                {
                    "age_group": s["age_group"],
                    "rationale": f"historical avg ROAS {s['avg_roas']} over {s['campaigns']} campaigns",
                    "expected_roas": s["avg_roas"],
                }
                for s in top
            ],
            "kpi_targets": {
                "roas": top[0]["avg_roas"] if top else cat["avg_roas"],
                "ctr": top[0]["avg_ctr"] if top else cat["avg_ctr"],
                "conversions": int(brief.total_budget_usd * 0.0004),
            },
            "reasoning": (
                f"Deterministic ranking of {brief.product_category} segments by historical "
                f"average ROAS across {cat['campaigns']} campaigns; KPI targets set to the "
                "top segment's historical averages."
            ),
        }
