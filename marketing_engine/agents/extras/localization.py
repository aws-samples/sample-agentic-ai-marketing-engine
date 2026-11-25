# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Localization Agent (Lab 3 stretch): adapts the creative package for another
market -- copy transcreation plus imagery direction, not literal translation."""

from __future__ import annotations

import json

from ..base import PipelineAgent

MARKETS = {
    "de-DE": "Germany — direct, precision-valuing tone; formal 'Sie' for 35+, informal 'du' for Gen Z",
    "ja-JP": "Japan — indirect, harmony-focused tone; seasonal references land well",
    "es-MX": "Mexico — warm, family-and-community framing; playful wordplay welcome",
    "fr-FR": "France — understated elegance; avoid superlatives and hard sells",
}


class LocalizationAgent(PipelineAgent):
    """Transcreates the campaign copy and imagery direction for another market."""

    name = "localization"
    ui_options = list(MARKETS)  # rendered as a dropdown next to the agent toggle

    def __init__(self, option: str = "de-DE"):
        self.market = option

    def system_prompt(self) -> str:
        return (
            "You are the Localization agent. Transcreate ad copy for the target market: "
            "adapt idiom, tone and cultural references (never literal translation), write "
            "in the market's language, and adjust the imagery direction if the visual "
            "language should shift. Return JSON: "
            '"market", "headline" (<= 6 words), "tagline" (one sentence), "cta" (<= 3 words), '
            '"channel_copy" (same channels as input), "imagery_notes", "reasoning".'
        )

    def build_prompt(self, ctx: dict) -> str:
        creative = ctx["creative"]
        # The selected variant's copy is what gets transcreated; the other variants,
        # image prompts and brand strip are context the model does not need to repeat.
        source = {k: creative.get(k) for k in ("headline", "tagline", "cta", "channel_copy", "tone", "style")}
        return (
            f"Target market: {self.market} ({MARKETS.get(self.market, 'adapt appropriately')}).\n"
            f"Brand guidelines still apply (palette and hard rules are global).\n"
            f"Source creative package:\n{json.dumps(source, indent=1, ensure_ascii=False)}"
        )

    def fallback(self, ctx: dict) -> dict:
        creative = ctx["creative"]
        tag = f"[{self.market}]"
        return {
            "market": self.market,
            "headline": f"{tag} {creative['headline']}",
            "tagline": f"{tag} {creative['tagline']}",
            "cta": f"{tag} {creative.get('cta', 'Learn more')}",
            "channel_copy": {ch: f"{tag} {c}" for ch, c in creative["channel_copy"].items()},
            "imagery_notes": "keep global palette; swap setting cues to local context",
            "reasoning": f"Deterministic pass: source copy tagged for {self.market} transcreation "
                         f"({MARKETS.get(self.market, '')}).",
        }

    # --- hard rules: the Extras card renders every one of these fields ---------------
    def validate(self, output: dict, ctx: dict) -> dict:
        """Guarantee the card's fields. A model answer that drops a key (most often the
        CTA) falls back to the source copy for that key alone; the market is always
        the one the user picked, whatever the model echoed back."""
        creative = ctx["creative"]
        output["market"] = self.market
        for key in ("headline", "tagline", "cta"):
            if not str(output.get(key) or "").strip():
                output[key] = creative.get(key, "")
        copy = output.get("channel_copy")
        output["channel_copy"] = copy if isinstance(copy, dict) and copy else dict(creative.get("channel_copy", {}))
        output.setdefault("imagery_notes", "")
        return output
