# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Optimizer Agent (weekly HITL loop): mathematical guardrails decide WHETHER to
propose; the model (Claude Opus) explains WHY and drafts the stakeholder note.
Humans approve or reject every proposal -- money only moves with sign-off.
"""

from __future__ import annotations

import json

from .. import models
from ..simulator import WeekChannelPerf


class OptimizerAgent:
    name = "optimizer"
    model_key = "optimizer"

    def __init__(self, rules: dict):
        self.shift_trigger = float(rules.get("budget_shift_trigger", 0.20))
        self.pause_trigger = float(rules.get("pause_channel_trigger", 0.50))
        self.max_proposals = int(rules.get("max_proposals_per_week", 1))
        self.focus = rules.get("optimization_focus", "balanced")

    def propose(self, week_no: int, perf: list[WeekChannelPerf], *, offline: bool = False) -> list[dict]:
        """Guardrails first: a proposal only exists if the math says so."""
        proposals = []
        best = max(perf, key=lambda p: p.delta_pct)
        for p in sorted(perf, key=lambda p: p.delta_pct):
            if len(proposals) >= self.max_proposals:
                break
            shortfall = -p.delta_pct / 100
            if shortfall >= self.pause_trigger:
                proposals.append({
                    "type": "pause_channel", "channel": p.channel, "week": week_no,
                    "trigger": f"{p.delta_pct}% vs forecast (pause threshold {self.pause_trigger:.0%})",
                })
            elif shortfall >= self.shift_trigger and p.channel != best.channel:
                amount = round((p.forecast_usd - p.actual_usd) / max(self.hint_roas(perf), 1.0), 2)
                proposals.append({
                    "type": "budget_shift", "from_channel": p.channel, "to_channel": best.channel,
                    "amount_usd": amount, "week": week_no,
                    "trigger": f"{p.delta_pct}% vs forecast (shift threshold {self.shift_trigger:.0%})",
                })
        for prop in proposals:
            prop["reasoning"] = self._reasoning(prop, perf, offline=offline)
        return proposals

    @staticmethod
    def hint_roas(perf: list[WeekChannelPerf]) -> float:
        return sum(p.roas for p in perf) / len(perf)

    def _reasoning(self, proposal: dict, perf: list[WeekChannelPerf], *, offline: bool) -> str:
        deterministic = (
            f"Guardrail triggered: {proposal['trigger']}. Optimization focus: {self.focus}. "
            "Reallocating toward the strongest performer limits wasted spend while the "
            "underperforming channel's fatigue trend is monitored."
        )
        if offline:
            return deterministic
        try:
            resp = models.complete(
                "You are the Optimizer agent for a live marketing campaign. In 3-4 sentences of "
                "plain prose (no markdown, no headers, no bold), explain this proposal to a "
                "marketing manager and note one risk of approving it. Be concrete; cite the "
                "numbers given.",
                f"Proposal: {json.dumps(proposal)}\nWeek performance: "
                f"{json.dumps([p.__dict__ for p in perf])}\nFocus: {self.focus}",
                model=self.model_key,
            )
            return resp.text.strip()
        except models.ModelUnavailable:
            return deterministic
