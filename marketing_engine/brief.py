# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Campaign brief: the user-editable input to the whole pipeline."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

VALID_CHANNELS = {"Display", "Video", "Search", "Social", "Audio", "CTV"}

PRESETS = {
    "lumina-skincare": {
        "brand_name": "Lumina Skincare",
        "product_category": "skincare",
        "description": "Clean-formula skincare brand building awareness with Gen Z",
    },
    "trailpeak": {
        "brand_name": "TrailPeak",
        "product_category": "outdoor_apparel",
        "description": "Outdoor apparel launch: paddle-board gear and adventure backpacks",
    },
    "voltedge": {
        "brand_name": "VoltEdge",
        "product_category": "gaming_accessories",
        "description": "Pro-grade gaming headset launching for the Q4 holiday season",
    },
    "city-lights-marathon": {
        "brand_name": "City Lights Marathon Series",
        "product_category": "live_events",
        "description": "Multi-city night marathon series promoted across NAMER, EMEA and APJ",
    },
}


class Constraints(BaseModel):
    max_channel_share: float = Field(0.40, ge=0.2, le=1.0)
    min_video_share: float = Field(0.0, ge=0.0, le=0.5)
    require_retargeting: bool = False


class CampaignBrief(BaseModel):
    preset: str
    brand_name: str
    product_category: str
    description: str
    objective: str = "brand_awareness"
    total_budget_usd: int = Field(ge=10_000, le=500_000)
    duration_weeks: int = Field(ge=2, le=12)
    channels: list[str]
    constraints: Constraints = Constraints()

    @field_validator("channels")
    @classmethod
    def _channels_valid(cls, v: list[str]) -> list[str]:
        bad = set(v) - VALID_CHANNELS
        if bad:
            raise ValueError(f"unknown channels: {bad}; pick from {sorted(VALID_CHANNELS)}")
        if not 2 <= len(v) <= 5:
            raise ValueError("pick 2-5 channels")
        return v

    @property
    def brand_slug(self) -> str:
        return self.preset if self.preset in PRESETS else "custom"


def load_brief(path: str | Path) -> CampaignBrief:
    raw = yaml.safe_load(Path(path).read_text())
    preset = raw.get("preset", "custom")
    identity = PRESETS.get(preset) or raw.get("custom", {})
    return CampaignBrief(
        preset=preset,
        brand_name=identity["brand_name"],
        product_category=identity["product_category"],
        description=identity["description"],
        objective=raw.get("objective", "brand_awareness"),
        total_budget_usd=raw["total_budget_usd"],
        duration_weeks=raw["duration_weeks"],
        channels=raw["channels"],
        constraints=Constraints(**raw.get("constraints", {})),
    )
