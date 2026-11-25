# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Custom-topic context data.

When a user describes their own campaign topic, the engine has no
historical rows to ground the Planner in. This module fills that gap with the
engine's standard split of responsibilities:

- Nova 2 Lite (the "light" model) proposes *priors* for the new category -
  base performance plus audience/channel affinities - as a small JSON object.
- Deterministic code validates those priors against a pydantic schema, then
  expands them into full synthetic history rows (same schema as the CSVs) and
  injects them into the in-memory DataStore. The model never writes data rows.
- If the model is unavailable or returns junk, we fall back to the nearest
  preset category (keyword match) and synthesize from its known priors, so a
  custom run always has coherent, topic-plausible grounding data.

The tables below are the single source of truth for the synthetic-data math;
scripts/generate_data.py imports them to build the shipped dataset.
"""

from __future__ import annotations

import hashlib
import logging
import random
import re
import threading
import time

from pydantic import BaseModel, Field, ValidationError, field_validator

from . import models
from .data_store import store

logger = logging.getLogger(__name__)

# --- Shared synthetic-data tables (also used by scripts/generate_data.py) --------

CATEGORIES = {
    "skincare": {"base_roas": 3.2, "base_ctr": 0.021, "cpm": 9.0},
    "outdoor_apparel": {"base_roas": 2.7, "base_ctr": 0.017, "cpm": 7.5},
    "gaming_accessories": {"base_roas": 3.6, "base_ctr": 0.026, "cpm": 8.0},
    "live_events": {"base_roas": 2.2, "base_ctr": 0.014, "cpm": 11.0},
    "consumer_electronics": {"base_roas": 2.9, "base_ctr": 0.018, "cpm": 8.5},
    "food_beverage": {"base_roas": 2.4, "base_ctr": 0.016, "cpm": 6.5},
}
OBJECTIVES = ["brand_awareness", "product_launch", "conversions", "retargeting", "event_promotion", "loyalty"]
AGE_GROUPS = ["18-24", "25-34", "35-44", "45-54", "55+"]
REGIONS = ["NAMER", "EMEA", "APJ", "LATAM"]
CHANNELS = ["Display", "Video", "Search", "Social", "Audio", "CTV"]

# Channel effectiveness by age group: the structure the Planner/Media Buyer should
# "discover" through the stats (younger skews Social/Video, older CTV/Search).
CHANNEL_AGE_AFFINITY = {
    "Display": {"18-24": 0.8, "25-34": 0.9, "35-44": 1.0, "45-54": 1.1, "55+": 1.1},
    "Video":   {"18-24": 1.3, "25-34": 1.2, "35-44": 1.0, "45-54": 0.9, "55+": 0.8},
    "Search":  {"18-24": 0.9, "25-34": 1.0, "35-44": 1.1, "45-54": 1.2, "55+": 1.2},
    "Social":  {"18-24": 1.4, "25-34": 1.3, "35-44": 1.0, "45-54": 0.8, "55+": 0.6},
    "Audio":   {"18-24": 1.1, "25-34": 1.1, "35-44": 1.0, "45-54": 0.9, "55+": 0.8},
    "CTV":     {"18-24": 0.8, "25-34": 0.9, "35-44": 1.1, "45-54": 1.2, "55+": 1.3},
}

# Keyword anchors for the deterministic fallback (checked in order, first hit wins).
_NEAREST_KEYWORDS = [
    ("skincare", ["skin", "beauty", "cosmetic", "cream", "serum", "spa", "makeup"]),
    ("outdoor_apparel", ["outdoor", "hik", "apparel", "clothing", "footwear", "sport", "fitness", "gear"]),
    ("gaming_accessories", ["gaming", "game", "esport", "headset", "console", "keyboard"]),
    ("live_events", ["event", "concert", "festival", "marathon", "tour", "show", "conference"]),
    ("food_beverage", ["food", "beverage", "drink", "snack", "coffee", "restaurant", "brew"]),
    ("consumer_electronics", ["electronic", "smart", "device", "gadget", "phone", "laptop", "appliance"]),
]


def nearest_category(text: str) -> str:
    """Deterministic keyword match onto a known category (fallback anchor).
    Keywords match at word starts only ("sport" must not match "esports")."""
    hay = text.lower()
    for category, words in _NEAREST_KEYWORDS:
        if any(re.search(rf"\b{w}", hay) for w in words):
            return category
    return "consumer_electronics"


# --- Priors: what the model proposes and the schema that gates it ----------------


class CategoryPriors(BaseModel):
    """Compact priors for one product category. The model proposes these; all
    numbers are range-clamped by validation, and the expansion below is pure code."""

    base_roas: float = Field(ge=1.5, le=4.5)
    base_ctr: float = Field(ge=0.008, le=0.035)
    cpm: float = Field(ge=4.0, le=15.0)
    age_affinity: dict[str, float]
    channel_affinity: dict[str, float]
    rationale: str = ""

    @field_validator("age_affinity")
    @classmethod
    def _ages_complete(cls, v: dict[str, float]) -> dict[str, float]:
        missing = set(AGE_GROUPS) - set(v)
        if missing:
            raise ValueError(f"age_affinity missing groups: {sorted(missing)}")
        return {g: min(max(float(v[g]), 0.5), 1.5) for g in AGE_GROUPS}

    @field_validator("channel_affinity")
    @classmethod
    def _channels_complete(cls, v: dict[str, float]) -> dict[str, float]:
        missing = set(CHANNELS) - set(v)
        if missing:
            raise ValueError(f"channel_affinity missing channels: {sorted(missing)}")
        return {c: min(max(float(v[c]), 0.5), 1.5) for c in CHANNELS}


_SYNTH_SYSTEM = (
    "You estimate marketing performance priors for a product category so an engine "
    "can synthesize plausible historical campaign data. Be realistic for the vertical; "
    "differentiate ages and channels that genuinely fit the product."
)


def synthesize_priors(category: str, brand_name: str, description: str, objective: str) -> CategoryPriors:
    """Ask Nova 2 Lite for category priors; schema-validate. Raises ModelUnavailable."""
    prompt = (
        f"Product category: {category}. Brand: {brand_name}. Campaign: {description}. "
        f"Objective: {objective}.\n\n"
        "Return JSON with exactly these keys:\n"
        f'- "base_roas": typical return on ad spend, 1.5-4.5\n'
        f'- "base_ctr": typical click-through rate, 0.008-0.035\n'
        f'- "cpm": typical cost per mille USD, 4.0-15.0\n'
        f'- "age_affinity": object mapping each of {AGE_GROUPS} to 0.5-1.5 '
        "(how well this product resonates with that age group; 1.0 = neutral)\n"
        f'- "channel_affinity": object mapping each of {CHANNELS} to 0.5-1.5 '
        "(how well the channel suits this product; 1.0 = neutral)\n"
        '- "rationale": one or two sentences on the strongest affinities'
    )
    raw = models.complete_json(_SYNTH_SYSTEM, prompt, model="light")
    try:
        return CategoryPriors(**raw)
    except (ValidationError, TypeError) as exc:
        raise models.ModelUnavailable(f"priors failed schema validation: {exc}") from exc


def fallback_priors(category: str, description: str) -> tuple[CategoryPriors, str]:
    """Deterministic priors anchored on the nearest preset category."""
    anchor = nearest_category(f"{category} {description}")
    params = CATEGORIES[anchor]
    return CategoryPriors(
        **params,
        age_affinity={g: 1.0 for g in AGE_GROUPS},
        channel_affinity={c: 1.0 for c in CHANNELS},
        rationale=f"deterministic fallback anchored on nearest preset category '{anchor}'",
    ), anchor


# --- Deterministic expansion: priors -> full history rows -------------------------


def build_campaign_rows(rng, cid: str, category: str, params: dict, picked: list[str],
                        age: str, region: str, objective: str, budget: int, duration: int,
                        affinity) -> tuple[dict, list[dict]]:
    """Expand one synthetic campaign into a campaigns.csv row + channel rows.

    `affinity(channel, age)` supplies the effectiveness multiplier. The rng call
    sequence is part of the determinism contract with scripts/generate_data.py -
    do not reorder calls.
    """
    channel_rows = []
    weights = [rng.uniform(0.6, 1.4) for _ in picked]
    total_w = sum(weights)
    c_spend = c_imp = c_clicks = c_conv = c_rev = 0.0
    for ch, w in zip(picked, weights):
        spend = round(budget * w / total_w, 2)
        aff = affinity(ch, age)
        noise = rng.uniform(0.75, 1.25)
        impressions = int(spend / params["cpm"] * 1000)
        ctr = params["base_ctr"] * aff * noise
        clicks = int(impressions * ctr)
        cvr = rng.uniform(0.015, 0.045) * aff
        conversions = int(clicks * cvr)
        roas = round(params["base_roas"] * aff * noise * rng.uniform(0.8, 1.2), 2)
        revenue = round(spend * roas, 2)
        channel_rows.append({
            "campaign_id": cid, "channel": ch, "spend": spend,
            "impressions": impressions, "clicks": clicks, "conversions": conversions,
            "ctr": round(ctr, 4), "roas": roas,
            "quality_score": round(rng.uniform(5.5, 9.5) * min(aff, 1.15), 1),
        })
        c_spend += spend; c_imp += impressions; c_clicks += clicks
        c_conv += conversions; c_rev += revenue

    campaign = {
        "campaign_id": cid, "product_category": category, "objective": objective,
        "audience_age_group": age, "region": region, "total_budget": budget,
        "duration_days": duration, "channels": "|".join(picked),
        "spend": round(c_spend, 2), "impressions": int(c_imp), "clicks": int(c_clicks),
        "conversions": int(c_conv), "revenue": round(c_rev, 2),
        "roas": round(c_rev / c_spend, 2) if c_spend else 0,
        "ctr": round(c_clicks / c_imp, 4) if c_imp else 0,
    }
    return campaign, channel_rows


def expand_rows(category: str, priors: CategoryPriors, n: int = 96) -> tuple[list[dict], list[dict]]:
    """Deterministically expand priors into n synthetic campaigns (seeded by category)."""
    seed = int(hashlib.sha256(category.encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    params = {"base_roas": priors.base_roas, "base_ctr": priors.base_ctr, "cpm": priors.cpm}

    def affinity(ch: str, age: str) -> float:
        combined = CHANNEL_AGE_AFFINITY[ch][age] * priors.channel_affinity[ch] * priors.age_affinity[age]
        return min(max(combined, 0.4), 1.8)

    campaigns, channel_rows = [], []
    for i in range(1, n + 1):
        campaign, rows = build_campaign_rows(
            rng, f"SYN-{seed:08x}-{i:03d}", category, params,
            picked=rng.sample(CHANNELS, rng.randint(2, 5)),
            age=rng.choice(AGE_GROUPS), region=rng.choice(REGIONS),
            objective=rng.choice(OBJECTIVES),
            budget=rng.choice([10, 25, 50, 75, 100, 150, 250, 500]) * 1000,
            duration=rng.choice([14, 28, 56, 84]), affinity=affinity,
        )
        campaigns.append(campaign)
        channel_rows.extend(rows)
    return campaigns, channel_rows


# --- Entry point -------------------------------------------------------------------

_lock = threading.Lock()
_generated: dict[str, dict] = {}  # category -> result summary (idempotence cache)


def _reset() -> None:
    """Test hook: forget which categories were already synthesized."""
    _generated.clear()


def has_history(category: str) -> bool:
    """True when the DataStore already holds rows for this category (presets
    always; custom categories after their first synthesized run)."""
    return any(c["product_category"] == category for c in store().campaigns)


def ensure_category_data(brief, *, offline: bool = False) -> dict:
    """Make sure the DataStore has rows for the brief's category.

    Returns a summary dict: {"source": "historical" | "model" | "fallback", ...}.
    "historical" means the category already had real rows (presets); otherwise
    synthetic rows were injected (or found cached from an earlier run).
    """
    category = brief.product_category
    with _lock:
        if category in _generated:
            return _generated[category]
        ds = store()
        if any(c["product_category"] == category for c in ds.campaigns):
            result = {"source": "historical", "category": category}
            _generated[category] = result
            return result

        started = time.time()
        source, model_id = "model", models.MODELS["light"]
        try:
            if offline:
                raise models.ModelUnavailable("offline mode")
            priors = synthesize_priors(category, brief.brand_name, brief.description, brief.objective)
            anchor = None
        except models.ModelUnavailable as exc:
            logger.info("custom-topic priors falling back (%s)", exc)
            priors, anchor = fallback_priors(category, brief.description)
            source, model_id = "fallback", ""

        campaigns, channel_rows = expand_rows(category, priors)
        ds.campaigns.extend(campaigns)
        ds.channels.extend(channel_rows)
        for row in channel_rows:
            ds._by_campaign[row["campaign_id"]].append(row)

        result = {
            "source": source, "category": category, "model_id": model_id,
            "campaigns_added": len(campaigns), "channel_rows_added": len(channel_rows),
            "anchor": anchor, "rationale": priors.rationale,
            "duration_s": round(time.time() - started, 2),
        }
        _generated[category] = result
        return result
