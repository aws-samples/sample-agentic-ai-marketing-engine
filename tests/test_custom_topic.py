# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Custom-topic data synthesis: schema gate, deterministic
expansion, fallback anchoring, and pipeline integration - all offline."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from marketing_engine import custom_topic, data_store, models  # noqa: E402
from marketing_engine.brief import CampaignBrief, Constraints  # noqa: E402
from marketing_engine.custom_topic import (  # noqa: E402
    CategoryPriors,
    ensure_category_data,
    expand_rows,
    fallback_priors,
    has_history,
    nearest_category,
    synthesize_priors,
)
from marketing_engine.data_store import store  # noqa: E402
from marketing_engine.pipeline import run_pipeline  # noqa: E402


def custom_brief(category: str, description: str = "Artisanal cat furniture launch") -> CampaignBrief:
    return CampaignBrief(
        preset="custom", brand_name="PurrfectPerch", product_category=category,
        description=description, objective="product_launch", total_budget_usd=50_000,
        duration_weeks=4, channels=["Social", "Video", "Search"],
        constraints=Constraints(),
    )


@pytest.fixture(autouse=True)
def clean_store():
    """Synthesis mutates the process-wide DataStore; reload it after each test."""
    yield
    custom_topic._reset()
    data_store.store.cache_clear()


def _valid_priors(**overrides) -> dict:
    base = {
        "base_roas": 2.8, "base_ctr": 0.019, "cpm": 8.0,
        "age_affinity": {g: 1.0 for g in custom_topic.AGE_GROUPS},
        "channel_affinity": {c: 1.0 for c in custom_topic.CHANNELS},
        "rationale": "test priors",
    }
    base.update(overrides)
    return base


def test_fallback_synthesis_offline_is_deterministic():
    brief = custom_brief("pet_supplies")
    assert not has_history("pet_supplies")

    result = ensure_category_data(brief, offline=True)
    assert result["source"] == "fallback"
    assert result["campaigns_added"] == 96

    # Agents can now ground in the synthesized category like any preset.
    assert has_history("pet_supplies")
    assert store().category_stats("pet_supplies")["campaigns"] == 96
    assert store().segment_performance("pet_supplies")
    assert store().channel_performance("pet_supplies")

    # Idempotent: a second run reuses the cache, no duplicate rows.
    again = ensure_category_data(brief, offline=True)
    assert again is result
    assert store().category_stats("pet_supplies")["campaigns"] == 96


def test_expansion_is_seeded_by_category():
    priors = CategoryPriors(**_valid_priors())
    a1, _ = expand_rows("quantum_kettles", priors)
    a2, _ = expand_rows("quantum_kettles", priors)
    b1, _ = expand_rows("other_topic", priors)
    assert a1 == a2                              # same category -> identical rows
    assert a1[0]["campaign_id"] != b1[0]["campaign_id"]  # distinct seed per category


def test_bad_model_output_fails_schema_and_falls_back(monkeypatch):
    junk = {"base_roas": 99.0, "base_ctr": 0.5, "cpm": 1.0, "age_affinity": {}, "channel_affinity": {}}
    monkeypatch.setattr(models, "complete_json", lambda *a, **k: junk)

    with pytest.raises(models.ModelUnavailable):
        synthesize_priors("pet_supplies", "PurrfectPerch", "cat furniture", "product_launch")

    result = ensure_category_data(custom_brief("pet_supplies"), offline=False)
    assert result["source"] == "fallback"
    assert has_history("pet_supplies")


def test_model_priors_shape_the_synthesized_data(monkeypatch):
    strong_social = _valid_priors(
        channel_affinity={"Social": 1.5, "Video": 1.2, "Search": 1.0,
                          "Display": 0.9, "Audio": 0.8, "CTV": 0.5},
        age_affinity={"18-24": 1.5, "25-34": 1.3, "35-44": 1.0, "45-54": 0.7, "55+": 0.5},
    )
    monkeypatch.setattr(models, "complete_json", lambda *a, **k: strong_social)

    result = ensure_category_data(custom_brief("cat_furniture"), offline=False)
    assert result["source"] == "model"

    channels = {c["channel"]: c["avg_roas"] for c in store().channel_performance("cat_furniture")}
    assert channels["Social"] > channels["CTV"]  # the priors are visible in the data
    top_segment = store().segment_performance("cat_furniture")[0]
    assert top_segment["age_group"] in ("18-24", "25-34")


def test_nearest_category_keyword_anchor():
    assert nearest_category("organic skincare serum") == "skincare"
    assert nearest_category("esports gaming chair") == "gaming_accessories"
    assert nearest_category("something entirely unrelated") == "consumer_electronics"
    priors, anchor = fallback_priors("trail_running_shoes", "trail running footwear")
    assert anchor == "outdoor_apparel"
    assert priors.base_roas == custom_topic.CATEGORIES["outdoor_apparel"]["base_roas"]


def test_pipeline_emits_data_synthesis_stage_for_custom_only():
    events = []
    result = run_pipeline(custom_brief("pet_supplies"), offline=True, activate=False,
                          on_stage=lambda n, t: events.append((n, t)))
    names = [t.agent for t in result.traces]
    assert names[0] == "data_synthesis"
    assert result.trace("data_synthesis").source == "fallback"
    assert [n for n, _ in events].count("data_synthesis") == 2  # started + done
    # the planner grounded in the synthesized rows
    assert result.trace("planner").output["segments"]

    # presets skip the stage entirely
    from marketing_engine.brief import PRESETS
    preset_brief = CampaignBrief(
        preset="voltedge", objective="brand_awareness", total_budget_usd=100_000,
        duration_weeks=4, channels=["Social", "Video"], **PRESETS["voltedge"],
    )
    preset_result = run_pipeline(preset_brief, offline=True, activate=False)
    assert "data_synthesis" not in [t.agent for t in preset_result.traces]
