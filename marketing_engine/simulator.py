# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Deterministic weekly performance simulator.

Seeded from the campaign identity so every run of a campaign sees consistent,
reproducible data -- and one channel is deliberately engineered to underperform
with worsening 'ad fatigue', so the Optimizer always has something real to find.
Approved optimizer actions change the allocation used for subsequent weeks.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass


def _fnv1a(text: str) -> int:
    h = 2166136261
    for b in text.encode():
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return h


class _Mulberry32:
    """Tiny deterministic PRNG (Mulberry32)."""

    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF

    def next(self) -> float:
        self.state = (self.state + 0x6D2B79F5) & 0xFFFFFFFF
        t = self.state
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + ((t ^ (t >> 7)) * (t | 61) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296


@dataclass
class WeekChannelPerf:
    channel: str
    forecast_usd: float
    actual_usd: float
    delta_pct: float          # negative = underperforming vs forecast
    roas: float
    fatigued: bool


class PerformanceSimulator:
    def __init__(self, campaign_key: str, allocations: list[dict], baseline_roas: float, weeks: int = 4):
        self.rng = _Mulberry32(_fnv1a(campaign_key))
        # Work in WEEKLY budgets: campaign allocation spread over the flight.
        self.allocations = {a["channel"]: float(a["budget_usd"]) / weeks for a in allocations}
        self.baseline_roas = baseline_roas
        # Deterministically pick the fatiguing channel: the weakest historical fit
        # (lowest share) that still carries real money. Channels the Media Buyer
        # only kept at its 1% floor are skipped, otherwise the Optimizer's first
        # proposal would be to move a few dollars - true, but not worth a meeting.
        total = sum(self.allocations.values()) or 1.0
        meaningful = [ch for ch, b in self.allocations.items() if b / total >= 0.10]
        self.fatigue_channel = min(meaningful or self.allocations, key=self.allocations.get)

    def week(self, week_no: int) -> list[WeekChannelPerf]:
        out = []
        for ch, weekly_budget in self.allocations.items():
            noise = 0.9 + self.rng.next() * 0.25          # 0.90 - 1.15
            if ch == self.fatigue_channel:
                fatigue = max(0.35, 1.0 - 0.18 * week_no)  # worsens each week
                noise *= fatigue
            forecast = weekly_budget * self.baseline_roas
            actual = forecast * noise
            out.append(WeekChannelPerf(
                channel=ch,
                forecast_usd=round(forecast, 2),
                actual_usd=round(actual, 2),
                # A channel zeroed out (what-if slider, paused channel) forecasts nothing
                # and delivers nothing: 0% off forecast, not a division by zero.
                delta_pct=round((actual - forecast) / forecast * 100, 1) if forecast else 0.0,
                roas=round(self.baseline_roas * noise, 2),
                fatigued=ch == self.fatigue_channel,
            ))
        return out

    def apply_action(self, action: dict) -> None:
        """An approved proposal reshapes future weeks' allocations."""
        kind = action["type"]
        if kind == "budget_shift":
            amount = action["amount_usd"]
            src, dst = action["from_channel"], action["to_channel"]
            self.allocations[src] = max(0.0, self.allocations[src] - amount)
            self.allocations[dst] = self.allocations[dst] + amount
        elif kind == "pause_channel":
            paused = action["channel"]
            freed = self.allocations.pop(paused, 0.0)
            if self.allocations:
                per = freed / len(self.allocations)
                for ch in self.allocations:
                    self.allocations[ch] += per
            if paused == self.fatigue_channel:
                # Approving the right pause FIXES the problem: no new fatigue appears.
                # (Rejecting it keeps the decline compounding -- consequences are visible.)
                self.fatigue_channel = None
