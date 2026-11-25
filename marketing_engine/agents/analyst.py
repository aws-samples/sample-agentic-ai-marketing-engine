# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Analyst Agent (step 3a, parallel with Creative): scenario modeling and risks.

The scenario numbers themselves come from the model or a deterministic band
around the Planner's baseline ROAS. The per-channel expected revenue is
computed AFTER the fact from the actual media plan and the historical
per-channel ROAS in data_store -- so the Forecast tab can show which channel
is carrying the projection, regardless of what the model wrote in prose.
"""

from __future__ import annotations

import json

from ..data_store import store
from .base import PipelineAgent


class AnalystAgent(PipelineAgent):
    name = "analyst"

    def system_prompt(self) -> str:
        return (
            "You are the Analyst agent. Given a campaign plan and budget allocation, model "
            "optimistic / base / pessimistic outcome scenarios and name the top risks and "
            'opportunities. Return JSON: "scenarios" ({optimistic, base, pessimistic} each '
            'with {roas, revenue_usd, note}), "risks" (list of strings), "opportunities" '
            '(list of strings), "reasoning".'
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        return (
            f"Campaign: {brief.brand_name}, budget ${brief.total_budget_usd:,}, "
            f"{brief.duration_weeks} weeks, objective {brief.objective}.\n"
            f"Planner KPI targets: {json.dumps(ctx['planner']['kpi_targets'])}\n"
            f"Allocation: {json.dumps(ctx['media_buyer']['allocations'])}\n\n"
            "Model the three scenarios around the KPI baseline and identify 3 risks and "
            "3 opportunities specific to this plan."
        )

    def fallback(self, ctx: dict) -> dict:
        brief = ctx["brief"]
        base_roas = float(ctx["planner"]["kpi_targets"]["roas"])
        budget = brief.total_budget_usd

        def scenario(mult: float, note: str) -> dict:
            return {
                "roas": round(base_roas * mult, 2),
                "revenue_usd": round(budget * base_roas * mult, 2),
                "note": note,
            }

        return {
            "scenarios": {
                "optimistic": scenario(1.25, "strong creative resonance, favorable auction prices"),
                "base": scenario(1.0, "performance in line with historical category averages"),
                "pessimistic": scenario(0.7, "auction inflation and creative fatigue"),
            },
            "risks": [
                "creative fatigue in the highest-share channel",
                "seasonal auction price inflation",
                "forecast built on category averages, not brand-specific history",
            ],
            "opportunities": [
                "retargeting pool grows over the flight, improving late-week CPA",
                "shift budget weekly toward outperforming channels",
                "localized creative variants for secondary regions",
            ],
            "reasoning": "Deterministic scenario band (+/-25%/-30%) around the Planner's "
                         "historical KPI baseline.",
        }

    # --- deterministic enrichment applied to BOTH model and fallback output --------
    def validate(self, output: dict, ctx: dict) -> dict:
        """Attach a per-channel expected revenue breakdown and a data-grounding
        summary. These are computed from the actual allocation and the historical
        per-channel ROAS, not asked of the model -- so numbers are consistent."""
        brief = ctx["brief"]
        allocations = ctx["media_buyer"]["allocations"]
        top_segment = ctx["planner"]["segments"][0]["age_group"]
        base_roas = float(ctx["planner"]["kpi_targets"]["roas"])
        cat_stats = store().category_stats(brief.product_category)

        # Historical ROAS per channel for this category + top audience segment.
        # If a channel is missing from the historical data (rare), fall back to
        # the campaign's baseline ROAS so we always get a number.
        perf = {
            p["channel"]: p
            for p in store().channel_performance(brief.product_category, top_segment)
        }
        per_channel = []
        for a in allocations:
            ch = a["channel"]
            channel_stat = perf.get(ch)
            avg_roas = float(channel_stat["avg_roas"]) if channel_stat else base_roas
            expected_revenue = round(float(a["budget_usd"]) * avg_roas, 2)
            per_channel.append({
                "channel": ch,
                "budget_usd": float(a["budget_usd"]),
                "share": float(a["share"]),
                "avg_roas": avg_roas,
                "expected_revenue_usd": expected_revenue,
                # observation count grounds the number: "based on N historical rows"
                "observations": int(channel_stat["observations"]) if channel_stat else 0,
            })
        per_channel.sort(key=lambda p: -p["expected_revenue_usd"])
        output["per_channel"] = per_channel

        # Data grounding summary rendered as a single line in the UI.
        output["grounding"] = {
            "category": brief.product_category,
            "segment": top_segment,
            "campaigns": cat_stats["campaigns"],
            "baseline_roas": base_roas,
            "spread": {"optimistic_pct": 25, "pessimistic_pct": -30},
        }
        return output
