# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""TEMPLATE for your own agent (Lab 3). Files starting with "_" are ignored.

To create an agent:
    1. Copy this file:        cp _template.py budget_pacing.py
    2. Remove the underscore assumptions: it works AS-IS after the copy.
    3. Reload the engine UI tab: your agent appears under "Extra agents".
    4. Run the pipeline with it enabled, then come back and edit the prompts.

The 4-method contract (same as every agent in this engine):
    system_prompt()  who the agent is and the JSON shape it must return
    build_prompt()   the grounded, per-run prompt (ctx has everything upstream)
    fallback()       deterministic answer when the model is unavailable
    validate()       optional hard rules applied to whatever comes back

ctx keys available to you: "brief" (the campaign), "planner", "media_buyer",
"analyst", "creative" (each agent's output dict, in pipeline order).
"""

from __future__ import annotations

import json

from ..base import PipelineAgent


class BudgetPacingAgent(PipelineAgent):
    """Projects weekly spend pacing and flags early budget exhaustion."""

    # This becomes the agent's id in the UI and CLI. Make it unique.
    name = "budget_pacing"

    def system_prompt(self) -> str:
        return (
            "You are the Budget Pacing agent. Given a campaign budget, duration and "
            "channel allocation, project weekly spend and flag pacing risks. Return "
            'JSON with keys: "weekly_spend_usd" (list of numbers, one per week), '
            '"pacing_risk" ("low" | "medium" | "high"), "notes" (1-2 sentences), '
            '"reasoning" (2-3 sentences).'
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        return (
            f"Campaign: {brief.brand_name}, total budget ${brief.total_budget_usd:,}, "
            f"{brief.duration_weeks} weeks.\n"
            f"Channel allocation: {json.dumps(ctx['media_buyer']['allocations'])}\n\n"
            "Project the weekly spend curve (launch weeks usually run 10-20% hot) and "
            "assess the pacing risk."
        )

    def fallback(self, ctx: dict) -> dict:
        brief = ctx["brief"]
        weekly = round(brief.total_budget_usd / brief.duration_weeks, 2)
        return {
            "weekly_spend_usd": [weekly] * brief.duration_weeks,
            "pacing_risk": "low",
            "notes": "Even pacing assumed across the flight.",
            "reasoning": "Deterministic fallback: budget divided evenly across "
                         f"{brief.duration_weeks} weeks at ${weekly:,.0f}/week.",
        }
