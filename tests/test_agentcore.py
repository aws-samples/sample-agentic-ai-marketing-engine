# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""AgentCore remote compliance (Lab 4): fallback-first behavior and the
runtime-side agent module, all offline."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from marketing_engine.agents import extras  # noqa: E402
from marketing_engine.agents.extras import compliance as compliance_mod  # noqa: E402
from marketing_engine.brief import PRESETS, CampaignBrief, Constraints  # noqa: E402
from marketing_engine.pipeline import run_pipeline  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agentcore" / "compliance"))


def make_brief() -> CampaignBrief:
    return CampaignBrief(
        preset="voltedge", objective="brand_awareness", total_budget_usd=100_000,
        duration_weeks=4, channels=["Social", "Video"], constraints=Constraints(),
        **PRESETS["voltedge"],
    )


def test_compliance_options_exposed_to_ui_and_cli():
    catalog = {a["id"]: a for a in extras.describe()}
    assert catalog["compliance"]["options"] == ["local", "agentcore"]
    agent = extras.from_cli_spec("compliance:agentcore")
    assert agent.option == "agentcore"
    assert extras.from_cli_spec("compliance").option == "local"


def test_remote_option_falls_back_offline_and_without_runtime(monkeypatch):
    """Fallback-first: offline, or no runtime deployed, must still answer."""
    brief = make_brief()
    ctx = {"brief": brief, "creative": {
        "headline": "VoltEdge: guaranteed victory", "tagline": "the #1 headset",
        "channel_copy": {"Social": "better than everything"}}}

    agent = extras.create("compliance", "agentcore")
    trace = agent.run(ctx, offline=True)
    assert trace.source == "fallback"
    assert trace.output["status"] == "warn"          # rules still caught the claims
    assert "AgentCore runtime unavailable" in trace.output["reasoning"]

    # online but no ARN discoverable -> same graceful fallback
    monkeypatch.delenv("AGENTCORE_COMPLIANCE_ARN", raising=False)
    monkeypatch.setattr(compliance_mod, "ARN_FILE", Path("/nonexistent/.agentcore.json"))
    trace = agent.run(ctx, offline=False)
    assert trace.source == "fallback"
    assert trace.output["findings"]


def test_remote_option_in_full_pipeline_offline():
    result = run_pipeline(
        make_brief(), offline=True, activate=False,
        extra_agents=[extras.from_cli_spec("compliance:agentcore")],
    )
    trace = result.trace("compliance")
    assert trace.source == "fallback"
    assert trace.output["status"] in ("pass", "warn", "block")


def test_runtime_agent_module_matches_local_rules():
    """agentcore/compliance/agent.py must screen exactly like the local agent."""
    import agent as runtime_agent  # from agentcore/compliance (path inserted above)

    creative = {"headline": "clinically proven glow", "tagline": "guaranteed results",
                "channel_copy": {"Social": "the #1 serum"}}
    remote = runtime_agent.screen_with_rules("skincare", creative)

    local = compliance_mod.ComplianceAgent().fallback(
        {"brief": CampaignBrief(
            preset="lumina-skincare", objective="brand_awareness", total_budget_usd=50_000,
            duration_weeks=4, channels=["Social", "Video"], **PRESETS["lumina-skincare"]),
         "creative": creative})

    assert remote["status"] == local["status"] == "warn"
    assert len(remote["findings"]) == len(local["findings"]) >= 3
    assert runtime_agent.BANNED_PHRASES == compliance_mod.BANNED_PHRASES


def test_rules_always_apply_even_when_model_says_pass(monkeypatch):
    """The Lab 4 redeploy exercise depends on this: a banned phrase must be
    flagged even when the model review comes back clean, locally AND hosted."""
    creative = {"headline": "VoltEdge: guaranteed victory", "tagline": "ok",
                "channel_copy": {}}

    # Hosted agent: model returns a clean pass; rule screen must still win.
    import agent as runtime_agent
    monkeypatch.setattr(runtime_agent, "refine_with_model",
                        lambda *a: {"status": "pass", "findings": [], "reasoning": "all clear"})
    out = runtime_agent.invoke({"product_category": "gaming_accessories", "creative": creative})
    assert out["status"] == "warn"
    assert any("guaranteed" in f["issue"] for f in out["findings"])

    # Local agent: same guarantee via the validate() hook.
    from marketing_engine import models
    monkeypatch.setattr(models, "complete_json",
                        lambda *a, **k: {"status": "pass", "findings": [], "reasoning": "all clear"})
    trace = extras.create("compliance").run({"brief": make_brief(), "creative": creative})
    assert trace.source == "model"
    assert trace.output["status"] == "warn"
    assert any("guaranteed" in f["issue"] for f in trace.output["findings"])


def test_lab4_brand_ban_exercise_mechanics(monkeypatch):
    """Banning the brand name (the lab's worked example) must always produce a
    finding, because the fallback headline is brand-prefixed by construction."""
    import agent as runtime_agent
    monkeypatch.setitem(runtime_agent.BANNED_PHRASES, "_all",
                        runtime_agent.BANNED_PHRASES["_all"] + ["voltedge"])
    creative = {"headline": "VoltEdge: made for what's next", "tagline": "pro audio",
                "channel_copy": {}}
    out = runtime_agent.screen_with_rules("gaming_accessories", creative)
    assert out["status"] == "warn"
    assert any("voltedge" in f["issue"] for f in out["findings"])


def test_runtime_entrypoint_payload_contract(monkeypatch):
    """The @app.entrypoint handler: rules-only result when the model is unreachable."""
    import agent as runtime_agent

    monkeypatch.setattr(runtime_agent, "refine_with_model", lambda *a: None)
    out = runtime_agent.invoke({
        "product_category": "gaming_accessories",
        "creative": {"headline": "best in class audio", "tagline": "ok",
                     "channel_copy": {}},
    })
    assert out["runtime"] == "agentcore"
    assert out["status"] == "warn"
    assert json.dumps(out)  # JSON-serializable end to end
