# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Creative image -> Activation agent -> DSP tools (MCP behind AgentCore Gateway).

Covers the crop, the composed ad unit, the agent's no-model tool sequence over a
fake MCP client, reading tool calls back from a model conversation, and the update
endpoint. No network, no AWS.
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

import api as engine_api  # noqa: E402
from marketing_engine import creative_image, dsp_gateway  # noqa: E402
from marketing_engine.agents.activation import ActivationAgent  # noqa: E402
from marketing_engine.brief import PRESETS, CampaignBrief  # noqa: E402

PIL = pytest.importorskip("PIL.Image")


def make_image(path: Path, w: int, h: int) -> Path:
    # Noise, not a flat color, so file size behaves like a real photo.
    PIL.frombytes("RGB", (w, h), os.urandom(w * h * 3)).save(path)
    return path


def brief() -> CampaignBrief:
    return CampaignBrief(preset="trailpeak", **PRESETS["trailpeak"], total_budget_usd=50_000,
                         duration_weeks=4, channels=["Social", "Video", "Display"])


# --------------------------------------------------------------------------- crop
@pytest.mark.parametrize("aspect,src,expected", [
    ("9:16", (768, 1344), (300, 600)),
    ("1:1", (1024, 1024), (300, 250)),
    ("16:9", (1344, 768), (300, 250)),
    (None, (1024, 1024), (300, 250)),
])
def test_crop_for_dsp_picks_exact_size_under_200kb(tmp_path, aspect, src, expected):
    out = creative_image.crop_for_dsp(make_image(tmp_path / "src.png", *src), aspect)
    assert (out["width"], out["height"]) == expected
    with PIL.open(out["path"]) as img:
        assert img.size == expected
    assert Path(out["path"]).stat().st_size <= creative_image.MAX_BYTES


# ------------------------------------------------------------ composed ad unit
VARIANT = {"angle_id": "playful", "angle": "Playful", "headline": "Peak season starts now",
           "tagline": "Gear that keeps up with first-timers and veterans alike.", "cta": "Get yours"}
PALETTE = ["#2D5A3D", "#8B8C89", "#F4A259"]   # TrailPeak: band = forest green, accent = orange


def test_palette_rules_mirror_the_ad_card():
    assert creative_image.pick_band_color(PALETTE) == "#2D5A3D"
    assert creative_image.pick_accent_color(PALETTE, "#2D5A3D") == "#F4A259"
    assert creative_image.pick_band_color(["#FFF6E9", "#FFFFFF"]) == "#1e293b"     # all light: slate
    assert creative_image.pick_band_color([]) == "#1e293b"
    assert creative_image.text_color_on("#2D5A3D") == "#ffffff"
    assert creative_image.text_color_on("#F4A259") == "#0f172a"


@pytest.mark.parametrize("aspect,src,expected", [("9:16", (768, 1344), (300, 600)), ("1:1", (1024, 1024), (300, 250))])
def test_compose_for_dsp_bakes_band_badge_and_tag_into_the_file(tmp_path, aspect, src, expected):
    out = creative_image.compose_for_dsp(make_image(tmp_path / "src.png", *src), aspect, variant=VARIANT,
                                         brand_name="TrailPeak", brand_slug="trailpeak", palette=PALETTE,
                                         tag="PLAYFUL v0 10:58Z", out_name="unit")
    assert (out["width"], out["height"]) == expected and out["band"] == "#2D5A3D" and out["accent"] == "#F4A259"
    assert Path(out["path"]).name.startswith("unit.") and Path(out["path"]).stat().st_size <= creative_image.MAX_BYTES
    with PIL.open(out["path"]) as img:
        assert img.size == expected
        w, h = img.size
        # Bottom-left corner sits on the solid band (noise source makes any other colour unlikely).
        r, g, b = img.getpixel((2, h - 2))[:3]
        assert abs(r - 0x2D) <= 6 and abs(g - 0x5A) <= 6 and abs(b - 0x3D) <= 6
        # The band holds light text: some near-white pixels exist in the band area.
        band = img.crop((0, h - h // 3, w, h))
        assert any(sum(band.getpixel((x, y))[:3]) > 600 for y in range(0, band.height, 2) for x in range(0, band.width, 2))
        # Top-left differs from the raw noise image: the brand badge was drawn there.
        assert img.getpixel((12, 12)) != PIL.open(tmp_path / "src.png").resize((w, w)).getpixel((12, 12))


def test_compose_for_dsp_monogram_fallback_for_brands_without_a_logo(tmp_path):
    out = creative_image.compose_for_dsp(make_image(tmp_path / "src.png", 1024, 1024), "1:1",
                                         variant={"headline": "Hello"}, brand_name="Acme Custom Co",
                                         brand_slug="no-such-brand", palette=["#C8B6E2", "#FFF6E9", "#4B2E5A"])
    assert creative_image.logo_path("no-such-brand") is None
    assert out["band"] == "#4B2E5A" and out["accent"] == "#C8B6E2"
    with PIL.open(out["path"]) as img:          # the accent-coloured monogram disc is at top-left
        r, g, b = img.getpixel((25, 25))[:3]
        assert abs(r - 0xC8) <= 8 and abs(g - 0xB6) <= 8 and abs(b - 0xE2) <= 8


def test_every_preset_brand_ships_a_logo():
    for slug in PRESETS:
        assert creative_image.logo_path(slug) is not None, slug
    assert creative_image.logo_path("custom") is not None


def test_stage_creative_names_the_object_after_variant_and_version(tmp_path, monkeypatch):
    uploads = []
    monkeypatch.setattr(dsp_gateway, "upload_creative", lambda path, key: uploads.append((path, key)) or f"s3://creatives/{key}")
    src = make_image(tmp_path / "creative-r1.png", 1024, 1024)
    staged = dsp_gateway.stage_creative(str(src), "1:1", "r1", 2, variant=VARIANT, brand_name="TrailPeak",
                                        brand_slug="trailpeak", palette=PALETTE, stamp="10:58Z")
    assert staged["s3_uri"] == "s3://creatives/r1/v2/creative-r1_playful_v2_300x250.png"
    assert (staged["width"], staged["height"]) == (300, 250) and Path(staged["path"]).exists()
    plain = dsp_gateway.stage_creative(str(src), "1:1", "r1", 0)          # no variant: crop only
    assert plain["s3_uri"].endswith("/r1/v0/creative-r1_dsp_300x250.png")


# ---------------------------------------------------------------- activation agent
class FakeMcp:
    """Stands in for the Gateway MCP client; answers like the tools Lambda."""

    def __init__(self, fail_attach=False):
        self.calls: list = []
        self.fail_attach = fail_attach

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def list_tools_sync(self):
        return []

    def call_tool_sync(self, _id, name, args):
        tool = dsp_gateway.tool_name(name)
        self.calls.append((tool, args))
        if tool == "create_campaign":
            res = {"ok": True, "campaign_id": "111", "ad_group_id": "222",
                   "steps": [{"step": "create-campaign", "status": "OK", "id": "111"},
                             {"step": "create-ad-group", "status": "OK", "id": "222"}]}
        elif tool == "attach_display_creative":
            res = {"ok": False, "error": "DSP said no"} if self.fail_attach else {
                "ok": True, "creative_id": "333", "steps": [{"step": "associate", "status": "OK", "id": "333"}]}
        else:
            res = {"ok": True, "categories": [{"id": "11", "name": "Outdoor Backpacks"}]}
        return {"status": "success", "toolUseId": _id, "content": [{"text": json.dumps(res)}]}


CREATIVE = {"headline": "First", "image_aspect": "9:16", "palette": PALETTE,
            "variants": [{"headline": "First", "angle_id": "aspirational", "angle": "Aspirational", "cta": "Go"},
                         {"headline": "Second pick", "angle_id": "rational", "angle": "Rational", "cta": "Go"}]}


def agent_ctx(**extra):
    return {"brief": brief(), "creative": CREATIVE, "_run_id": "r1",
            "media_buyer": {"allocations": [{"channel": "Social", "budget_usd": 30_000},
                                            {"channel": "Video", "budget_usd": 20_000}]}, **extra}


@pytest.fixture
def mcp(monkeypatch):
    fake = FakeMcp()
    monkeypatch.setattr(dsp_gateway, "mcp_client", lambda: fake)
    return fake


def test_agent_without_image_creates_campaign_and_skips_creative(mcp):
    steps = []
    trace = ActivationAgent(on_step=lambda s, r: steps.append(s)).run(
        agent_ctx(_image_error="model access denied"), offline=True)
    act = trace.output["activation"]
    assert [c[0] for c in mcp.calls] == ["search_product_categories", "create_campaign"]
    camp = mcp.calls[1][1]
    assert camp["product_category_ids"] == ["11"]                 # the id the DSP's search returned
    assert camp["budget_usd"] == 50_000 and camp["kpi"] == "REACH"
    assert act["status"] == "PARTIAL_NO_CREATIVE" and act["ad_group_id"] == "222"
    assert act["steps"][-1] == {"step": "creative", "status": "SKIPPED_NO_IMAGE", "id": None,
                                "reason": "model access denied"}
    assert steps == ["search-categories", "create-campaign", "create-ad-group", "creative"]
    assert trace.source == "fallback"


def test_agent_with_image_attaches_creative_named_after_the_picked_variant(mcp):
    image = {"s3_uri": "s3://creatives/r1/v0/a.png", "width": 300, "height": 600}
    trace = ActivationAgent(stamp="10:58Z").run(agent_ctx(_dsp_image=image, _selected_variant=1), offline=True)
    act = trace.output["activation"]
    attach = mcp.calls[-1][1]
    # Variant id in the key: picking another variant on the same image is a new creative.
    assert attach["ad_group_id"] == "222" and attach["idempotency_key"] == "r1:creative:v0:rational"
    assert attach["creative_name"] == "TrailPeak - Rational v0 10:58Z - Second pick"
    assert act["status"] == "CREATED_INACTIVE" and act["creative_id"] == "333" and act["image_version"] == 0
    assert act["creative_variant"] == "rational" and act["creative_name"] == attach["creative_name"]


def test_creative_name_stays_within_the_dsp_limit():
    long = {**CREATIVE, "variants": [{"angle_id": "aspirational", "angle": "Aspirational",
                                      "headline": "A very long headline " * 6}]}
    ctx = {**agent_ctx(), "creative": long}
    ctx["brief"] = brief().model_copy(update={"brand_name": "City Lights Marathon Series Worldwide Edition"})
    name = ActivationAgent(image_version=12, stamp="23:59Z")._creative_name(ctx)
    assert len(name) <= 90 and name.startswith("City Lights Marathon Series Wo - Aspirational v12 23:59Z")


def test_agent_update_mode_replaces_the_previous_creative(mcp):
    existing = {"dsp_campaign_id": "111", "status": "CREATED_INACTIVE", "mode": "live",
                "steps": [{"step": "create-campaign", "status": "OK", "id": "111"}],
                "ad_group_id": "222", "creative_id": "old", "image_version": 0}
    image = {"s3_uri": "s3://creatives/r1/v2/a.png", "width": 300, "height": 250}
    trace = ActivationAgent("update", existing=existing, image_version=2, stamp="11:00Z").run(
        agent_ctx(_dsp_image=image), offline=True)
    tool, args = mcp.calls[-1]
    assert tool == "attach_display_creative" and args["replace_creative_id"] == "old"
    assert args["idempotency_key"] == "r1:creative:v2:aspirational"
    act = trace.output["activation"]
    assert act["creative_id"] == "333" and act["image_version"] == 2 and len(act["steps"]) == 2
    assert act["creative_variant"] == "aspirational" and act["creative_name"].startswith("TrailPeak - Aspirational v2 11:00Z")


def test_agent_reports_gateway_outage_instead_of_failing_the_run(monkeypatch):
    def boom():
        raise RuntimeError("gateway unreachable")
    monkeypatch.setattr(dsp_gateway, "mcp_client", boom)
    act = ActivationAgent().run(agent_ctx(), offline=True).output["activation"]
    assert act["status"].startswith("FAILED: DSP tools unavailable")


def test_tool_calls_are_read_back_from_the_model_conversation():
    messages = [
        {"role": "assistant", "content": [{"toolUse": {"toolUseId": "t1", "name": "dsp___create_campaign",
                                                       "input": {"product_category_ids": ["11"]}}}]},
        {"role": "user", "content": [{"toolResult": {"toolUseId": "t1", "status": "success",
                                                     "content": [{"text": '{"ok": true, "campaign_id": "111"}'}]}}]},
    ]
    assert ActivationAgent._calls_from_messages(messages) == [
        ("create_campaign", {"product_category_ids": ["11"]}, {"ok": True, "campaign_id": "111"})]


# ------------------------------------------------------------------ update endpoint
@pytest.fixture
def live_run(monkeypatch, tmp_path, mcp):
    monkeypatch.setattr(dsp_gateway, "configured", lambda: True)
    monkeypatch.setattr(dsp_gateway, "upload_creative", lambda path, key: f"s3://creatives/{key}")
    monkeypatch.setattr(engine_api, "OFFLINE", True)       # agent uses its fixed tool sequence
    img = make_image(tmp_path / "regen.png", 1024, 1024)
    first = {"dsp_campaign_id": "111", "status": "PARTIAL_NO_CREATIVE", "steps": [], "mode": "live",
             "ad_group_id": "222", "creative_id": "", "image_version": -1}
    engine_api.RUNS["r1"] = {
        "status": "done", "stages": [], "started": 0, "image": str(img), "image_version": 1,
        "result": {"brief": brief().model_dump(), "activation": first,
                   "agents": {"creative": {"output": {**CREATIVE, "image_aspect": "1:1"}},
                              "media_buyer": {"output": {"allocations": []}}}},
    }
    yield mcp
    engine_api.RUNS.pop("r1", None)


def test_update_endpoint_attaches_creative_after_regenerate(live_run):
    out = engine_api.update_activation("r1", engine_api.ActivationUpdate(selected_variant=1))
    assert out["status"] == "CREATED_INACTIVE" and out["creative_id"] == "333" and out["image_version"] == 1
    args = live_run.calls[-1][1]
    # Composed ad unit: object named after the picked variant and version, 300x250 for 1:1.
    assert args["image_s3_uri"] == "s3://creatives/r1/v1/creative-r1_rational_v1_300x250.png"
    assert (args["width"], args["height"]) == (300, 250) and "replace_creative_id" not in args
    assert args["creative_name"].startswith("TrailPeak - Rational v1 ") and args["creative_name"].endswith("- Second pick")
    assert out["creative_variant"] == "rational"
    assert engine_api.RUNS["r1"]["stages"][-1]["stage"] == "activation"
    # The composed file is kept for the "as uploaded" preview route.
    preview = engine_api.run_dsp_image("r1")
    assert Path(preview.path).name == "creative-r1_rational_v1_300x250.png"
    assert engine_api.run_status("r1")["has_dsp_image"] is True
    with pytest.raises(HTTPException) as exc:                 # same image, same variant: nothing to do
        engine_api.update_activation("r1", engine_api.ActivationUpdate(selected_variant=1))
    assert exc.value.status_code == 409
    # Same image, other variant: a new creative replaces the previous one.
    out = engine_api.update_activation("r1", engine_api.ActivationUpdate(selected_variant=0))
    args = live_run.calls[-1][1]
    assert args["replace_creative_id"] == "333" and args["idempotency_key"] == "r1:creative:v1:aspirational"
    assert args["image_s3_uri"].endswith("/creative-r1_aspirational_v1_300x250.png") and out["creative_variant"] == "aspirational"


def test_dsp_image_route_404s_before_any_upload(live_run):
    engine_api.RUNS["r1"].pop("dsp_image", None)
    with pytest.raises(HTTPException) as exc:
        engine_api.run_dsp_image("r1")
    assert exc.value.status_code == 404


def test_update_endpoint_requires_live_ad_group_and_image(live_run):
    run = engine_api.RUNS["r1"]
    run["image"] = None
    with pytest.raises(HTTPException) as exc:
        engine_api.update_activation("r1", engine_api.ActivationUpdate())
    assert exc.value.status_code == 400
    run["result"]["activation"]["mode"] = "simulated"
    with pytest.raises(HTTPException):
        engine_api.update_activation("r1", engine_api.ActivationUpdate())
