# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Offline smoke tests: the whole engine must run deterministically with no AWS access."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from marketing_engine.agents import OptimizerAgent  # noqa: E402
from marketing_engine.brief import PRESETS, CampaignBrief, Constraints  # noqa: E402
from marketing_engine.pipeline import run_pipeline  # noqa: E402
from marketing_engine.simulator import PerformanceSimulator  # noqa: E402


def make_brief(preset: str = "lumina-skincare", **overrides) -> CampaignBrief:
    identity = PRESETS[preset]
    defaults = dict(
        preset=preset, objective="brand_awareness", total_budget_usd=100_000,
        duration_weeks=4, channels=["Social", "Video", "Search", "Display"],
        constraints=Constraints(max_channel_share=0.40, min_video_share=0.20, require_retargeting=True),
        **identity,
    )
    defaults.update(overrides)
    return CampaignBrief(**defaults)


@pytest.mark.parametrize("preset", list(PRESETS))
def test_pipeline_offline_all_presets(preset):
    result = run_pipeline(make_brief(preset), offline=True)
    assert {t.agent for t in result.traces} == {"planner", "media_buyer", "analyst", "creative"}
    # Offline: the in-process simulation stands in for the DSP tools (no image offline,
    # so only the campaign + ad group steps run, as with the real tools).
    assert result.activation and result.activation.status == "SIMULATED"
    assert [s["step"] for s in result.activation.steps] == ["create-campaign", "create-ad-group"]
    for t in result.traces:
        assert t.source == "fallback" and t.reasoning


def test_media_buyer_constraints_enforced():
    brief = make_brief()
    result = run_pipeline(brief, offline=True, activate=False)
    allocs = result.trace("media_buyer").output["allocations"]
    shares = {a["channel"]: a["share"] for a in allocs}
    assert abs(sum(shares.values()) - 1.0) < 0.01
    assert max(shares.values()) <= brief.constraints.max_channel_share + 0.011
    assert shares["Video"] >= brief.constraints.min_video_share - 0.011
    assert any(a["retargeting_line_item"] for a in allocs if a["channel"] == "Search")
    total = sum(a["budget_usd"] for a in allocs)
    assert abs(total - brief.total_budget_usd) < brief.total_budget_usd * 0.02


SKEWED = {"Search": 0.70, "Social": 0.10, "Video": 0.10, "Display": 0.10}


def test_media_buyer_clamp_lands_exactly_on_the_cap():
    """A skewed model proposal must land ON the 40% cap, not drift back over it the
    way cap-then-renormalize did (it landed on 41.86%). Water-filling pins the
    capped channel and re-spreads the rest, so the shares still sum to 1."""
    from marketing_engine.agents.media_buyer import MediaBuyerAgent

    brief = make_brief()
    proposal = {"allocations": [{"channel": ch, "share": s} for ch, s in SKEWED.items()]}
    out = MediaBuyerAgent().validate(proposal, {"brief": brief})
    shares = {a["channel"]: a["share"] for a in out["allocations"]}
    assert shares["Search"] == 0.40
    assert shares["Video"] >= 0.20
    assert abs(sum(shares.values()) - 1.0) < 1e-6
    assert sum(a["budget_usd"] for a in out["allocations"]) == brief.total_budget_usd


def test_fit_shares_per_channel_cap_and_infeasible_rules():
    """Track A's extension tightens one channel's cap: Search sits at exactly 25%.
    When the rules cannot all hold (two channels, 40% cap) the result is scaled so
    it still sums to 1 and the Guardrails panel can show the rule that gave way."""
    from marketing_engine.agents.media_buyer import fit_shares

    caps = {ch: 0.40 for ch in SKEWED}
    caps["Search"] = min(caps["Search"], 0.25)
    shares = fit_shares(SKEWED, caps, {"Video": 0.20})
    assert round(shares["Search"], 6) == 0.25
    assert abs(sum(shares.values()) - 1.0) < 1e-9

    infeasible = fit_shares({"Search": 0.7, "Display": 0.3}, {"Search": 0.4, "Display": 0.4})
    assert infeasible == {"Search": 0.5, "Display": 0.5}


def test_creative_no_faces_rule_survives():
    result = run_pipeline(make_brief("voltedge"), offline=True, activate=False)
    out = result.trace("creative").output
    # Exclusions live in the NEGATIVE prompt (mentioning them positively backfires).
    neg = out["image_negative_prompt"].lower()
    assert "people" in neg and "faces" in neg
    assert "no people" not in out["image_prompt"].lower()


def test_simulator_deterministic_and_fatigue():
    brief = make_brief("trailpeak")
    plan = run_pipeline(brief, offline=True, activate=False).trace("media_buyer").output
    sim1 = PerformanceSimulator("k", plan["allocations"], 3.0)
    sim2 = PerformanceSimulator("k", plan["allocations"], 3.0)
    w1a, w1b = sim1.week(3), sim2.week(3)
    assert [p.actual_usd for p in w1a] == [p.actual_usd for p in w1b]  # deterministic
    fatigued = [p for p in sim1.week(4) if p.fatigued]
    assert fatigued and fatigued[0].delta_pct < 0  # engineered underperformer exists


def test_simulator_zero_budget_channel_is_flat_not_a_crash():
    """Track C's what-if sliders (and an approved shift) can zero a channel out: the
    week must still compute, with that channel at 0 forecast, 0 actual, 0% delta."""
    sim = PerformanceSimulator("z", [
        {"channel": "Search", "budget_usd": 0.0},
        {"channel": "Video", "budget_usd": 40_000.0},
    ], 3.0)
    week = {p.channel: p for p in sim.week(2)}
    assert (week["Search"].forecast_usd, week["Search"].actual_usd, week["Search"].delta_pct) == (0.0, 0.0, 0.0)
    assert week["Video"].forecast_usd > 0


def test_creative_regeneration_follows_the_picked_variant():
    """Regenerate with the Playful card picked: the top-level fields (image prompt,
    copy that reaches the DSP) come from that variant, and the reasoning says what
    changed instead of repeating the first run's sentence."""
    from marketing_engine.agents import CreativeAgent

    brief = make_brief("voltedge")
    first = run_pipeline(brief, offline=True, activate=False)
    ctx = {"brief": brief, "planner": first.trace("planner").output,
           "media_buyer": first.trace("media_buyer").output}
    previous = first.trace("creative").output
    assert previous["selected_variant"] == 0
    assert previous["reasoning"].startswith("Produced three copy variants")

    agent = CreativeAgent(style="bold", tone="urgent", selected_variant=2, previous=previous)
    out = agent.run(ctx, offline=True).output
    picked = out["variants"][2]
    assert out["selected_variant"] == 2 and picked["angle_id"] == "playful"
    assert out["image_prompt"] == picked["image_prompt"]
    assert out["headline"] == picked["headline"] and out["cta"] == picked["cta"]
    assert out["reasoning"].startswith("Regenerated all three variants")
    assert "style minimalist -> bold" in out["reasoning"]
    assert "tone conversational -> urgent" in out["reasoning"]
    assert "The Playful variant is selected" in out["reasoning"]
    for v in out["variants"]:                       # each variant's own reasoning is shown
        assert v["reasoning"] in out["reasoning"]


def test_optimizer_thresholds_change_behavior():
    brief = make_brief("voltedge")
    plan = run_pipeline(brief, offline=True, activate=False).trace("media_buyer").output
    aggressive = OptimizerAgent({"budget_shift_trigger": 0.05, "max_proposals_per_week": 3})
    conservative = OptimizerAgent({"budget_shift_trigger": 0.45, "pause_channel_trigger": 0.90})
    sim = PerformanceSimulator("x", plan["allocations"], 3.0)
    perf = sim.week(4)  # late week: fatigue is strong
    assert len(aggressive.propose(4, perf, offline=True)) >= len(conservative.propose(4, perf, offline=True))
    assert len(aggressive.propose(4, perf, offline=True)) >= 1


def test_approved_action_changes_future_weeks():
    brief = make_brief()
    plan = run_pipeline(brief, offline=True, activate=False).trace("media_buyer").output
    sim = PerformanceSimulator("y", plan["allocations"], 3.0)
    opt = OptimizerAgent({"budget_shift_trigger": 0.10, "max_proposals_per_week": 1})
    perf = sim.week(3)
    proposals = opt.propose(3, perf, offline=True)
    assert proposals
    before = dict(sim.allocations)
    sim.apply_action(proposals[0])
    assert sim.allocations != before


def test_stretch_agents_wire_in():
    from marketing_engine.agents import extras

    result = run_pipeline(
        make_brief("voltedge"), offline=True, activate=False,
        extra_agents=[extras.create("compliance"), extras.create("localization", "ja-JP")],
    )
    names = [t.agent for t in result.traces]
    assert names[-2:] == ["compliance", "localization"]
    assert result.trace("compliance").output["status"] in ("pass", "warn", "block")
    loc = result.trace("localization").output
    assert loc["market"] == "ja-JP"
    # The Extras card renders the transcreated copy on an ad card: every field the
    # card reads must be present even on the deterministic fallback path.
    assert all(str(loc[k]).strip() for k in ("headline", "tagline", "cta"))
    assert set(loc["channel_copy"]) == set(result.trace("creative").output["channel_copy"])
    # CLI spec parsing
    assert extras.from_cli_spec("localization:de-DE").market == "de-DE"
    assert extras.from_cli_spec("compliance").name == "compliance"


def test_localization_validate_fills_gaps_from_source():
    """A model answer that drops the CTA (or sends the wrong market) is repaired from
    the source creative instead of breaking the card: validators enforce the contract."""
    from marketing_engine.agents import extras

    agent = extras.create("localization", "fr-FR")
    creative = {"headline": "glow on", "tagline": "soft light, every day", "cta": "Discover more",
                "channel_copy": {"Social": "s", "Video": "v"}}
    out = agent.validate({"market": "de-DE", "headline": "la lumière", "tagline": "", "channel_copy": None},
                         {"creative": creative})
    assert out["market"] == "fr-FR"
    assert out["headline"] == "la lumière"
    assert out["tagline"] == "soft light, every day" and out["cta"] == "Discover more"
    assert out["channel_copy"] == creative["channel_copy"]
    assert out["imagery_notes"] == ""


def test_extras_discovery_registry():
    """Lab 3 contract: a file dropped into agents/extras/ is discovered with no
    registration step, and underscore-prefixed files are ignored."""
    from marketing_engine.agents import extras

    registry = extras.discover()
    assert {"compliance", "localization"} <= set(registry)
    assert "budget_pacing" not in registry  # _template.py must be ignored
    catalog = {a["id"]: a for a in extras.describe()}
    assert catalog["localization"]["options"] == ["de-DE", "ja-JP", "es-MX", "fr-FR"]
    assert catalog["compliance"]["description"]


def test_compliance_catches_banned_phrase():
    from marketing_engine.agents.extras.compliance import ComplianceAgent

    brief = make_brief("lumina-skincare")
    ctx = {
        "brief": brief,
        "creative": {
            "headline": "lumina: clinically proven glow",
            "tagline": "guaranteed results",
            "channel_copy": {"Social": "the #1 serum"},
        },
    }
    out = ComplianceAgent().run(ctx, offline=True).output
    assert out["status"] == "warn"
    assert len(out["findings"]) >= 3
