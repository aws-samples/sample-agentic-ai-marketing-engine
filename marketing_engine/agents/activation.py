# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Activation Agent (step 4): launches the plan on a DSP through MCP tools.

The tools live behind AgentCore Gateway (dsp_gateway.py); this agent only decides
how to use them: which product category fits the brand, which KPI matches the
objective, and whether there is a creative to attach. Hard limits (budget cap,
INACTIVE state, one campaign per run) are enforced by the tools, not the prompt.

Same contract as every other agent: system_prompt / build_prompt / fallback /
validate. run() is overridden because the model works through a tool-use loop
instead of returning one JSON object. Fallback-first still holds: if the model is
unavailable, fallback() calls the same tools in a fixed order, and the idempotency
keys make that safe even after a partial model run.

Two modes:
  launch  campaign + ad group (+ creative when the run has an image)
  update  rebuild the creative from a regenerated image, retiring the old one
"""

from __future__ import annotations

import time
import uuid

from .. import dsp_gateway, models
from ..activation import OBJECTIVE_TO_KPI, ActivationResult, generated_category_id
from .base import AgentTrace, PipelineAgent


class ActivationAgent(PipelineAgent):
    name = "activation"

    def __init__(self, mode: str = "launch", *, existing: dict | None = None,
                 image_version: int = 0, on_step=None, stamp: str | None = None):
        self.mode = mode
        self.existing = existing or {}        # update mode: the run's current activation
        self.image_version = image_version
        self.on_step = on_step
        # UTC time of this activation, part of the creative name so a viewer in the DSP
        # console can tell which upload is which (tests pass a fixed value).
        self.stamp = stamp or time.strftime("%H:%MZ", time.gmtime())

    # --- contract ----------------------------------------------------------------
    def system_prompt(self) -> str:
        return (
            "You are the Activation agent of a marketing engine. You launch an approved "
            "media plan on the DSP using only the tools provided. Rules: call each "
            "write tool (create_campaign, attach_display_creative) at most once, with "
            "exactly the idempotency key, budget, image and names given in the brief; "
            "never invent ids - use the ids the tools return; if a tool returns ok=false, "
            "read the error, fix your input once, and otherwise stop. Map the objective "
            "to a KPI: brand_awareness, product_launch, event_promotion and loyalty -> "
            "REACH; conversions -> COST_PER_ACTION; retargeting -> RETURN_ON_AD_SPEND. "
            "Everything you create is INACTIVE; nothing is served or billed. When done, "
            "reply in 2-3 plain sentences: what you created and why you chose that "
            "product category and KPI."
        )

    def build_prompt(self, ctx: dict) -> str:
        brief = ctx["brief"]
        image = ctx.get("_dsp_image")
        if self.mode == "update":
            return (
                f"Replace the display creative on ad group {self.existing['ad_group_id']}"
                f"{' (current creative ' + self.existing['creative_id'] + ')' if self.existing.get('creative_id') else ''}"
                f" with the regenerated image {image['s3_uri']} ({image['width']}x{image['height']}).\n"
                f"Creative name: {self._creative_name(ctx)}\n"
                f"Idempotency key: {self._key(ctx, 'creative')}\n"
                "Call attach_display_creative once"
                f"{', with replace_creative_id set to the current creative' if self.existing.get('creative_id') else ''}."
            )
        budget = self._budget(ctx)
        lines = [
            f"Brand: {brief.brand_name} - {brief.description}",
            f"Engine product category: {brief.product_category.replace('_', ' ')}",
            f"Objective: {brief.objective}",
            f"Budget: {budget:.0f} USD (the Media Buyer's total allocation)",
            f"Flight: {brief.duration_weeks * 7} days",
            f"Campaign name: {brief.brand_name}",
            f"Idempotency key for create_campaign: {self._key(ctx, 'campaign')}",
        ]
        if image:
            lines += [
                f"Creative image: {image['s3_uri']} ({image['width']}x{image['height']})",
                f"Creative name: {self._creative_name(ctx)}",
                f"Idempotency key for attach_display_creative: {self._key(ctx, 'creative')}",
                "Steps: search_product_categories, then create_campaign, then "
                "attach_display_creative on the new ad group.",
            ]
        else:
            lines += [
                f"Creative image: none ({ctx.get('_image_error') or 'no image for this run'}). "
                "Do NOT call attach_display_creative; it would fail without an image.",
                "Steps: search_product_categories, then create_campaign.",
            ]
        return "\n".join(lines)

    def fallback(self, ctx: dict) -> dict:
        """Deterministic tool sequence without a model (same tools, same keys)."""
        raise NotImplementedError("ActivationAgent.run() drives fallback through the MCP client")

    def validate(self, output: dict, ctx: dict) -> dict:
        """Turn the tool results into the ActivationResult the UI and Optimizer read."""
        calls = output["calls"]
        # The category the agent settled on is the one it passed to create_campaign.
        chosen = next((args.get("product_category_ids", [None])[0] for tool, args, _ in calls
                       if tool == "create_campaign"), None)
        steps: list[dict] = []
        by_tool: dict[str, dict] = {}
        for tool, _args, result in calls:
            by_tool[tool] = result
            if tool == "search_product_categories" and result.get("ok"):
                steps.append({"step": "search-categories", "status": "OK", "id": chosen})
            for st in result.get("steps", []):
                steps.append(st)
            if not result.get("ok"):
                steps.append({"step": tool.replace("_", "-"), "status": "FAILED",
                              "id": None, "reason": result.get("error", "unknown error")})

        if self.mode == "update":
            attach = by_tool.get("attach_display_creative") or {}
            prev = self.existing
            merged = list(prev.get("steps", [])) + steps
            if attach.get("ok"):
                result = ActivationResult(**{**prev, "steps": merged, "status": "CREATED_INACTIVE",
                                             "creative_id": attach["creative_id"],
                                             "image_version": self.image_version,
                                             "creative_variant": self._variant(ctx)[1],
                                             "creative_name": self._creative_name(ctx)})
            else:
                result = ActivationResult(**{**prev, "steps": merged,
                                             "status": f"UPDATE_FAILED: {attach.get('error', 'tool not called')}"})
            return {"activation": result.__dict__, "reasoning": output["reasoning"]}

        camp = by_tool.get("create_campaign") or {}
        attach = by_tool.get("attach_display_creative")
        if not camp.get("ok"):
            status = f"FAILED: {camp.get('error', 'create_campaign was not called')}"
        elif attach is None:
            if not ctx.get("_dsp_image"):
                steps.append({"step": "creative", "status": "SKIPPED_NO_IMAGE", "id": None,
                              "reason": ctx.get("_image_error") or "no creative image for this run"})
            status = "PARTIAL_NO_CREATIVE"
        elif attach.get("ok"):
            status = "CREATED_INACTIVE"
        else:
            status = f"PARTIAL_CREATIVE_FAILED: {attach.get('error')}"
        attached = bool((attach or {}).get("ok"))
        result = ActivationResult(
            dsp_campaign_id=str(camp.get("campaign_id") or uuid.uuid4()), status=status,
            steps=steps, mode="live",
            ad_group_id=str(camp.get("ad_group_id") or ""),
            creative_id=str((attach or {}).get("creative_id") or ""),
            image_version=self.image_version if attached else -1,
            creative_variant=self._variant(ctx)[1] if attached else "",
            creative_name=self._creative_name(ctx) if attached else "",
        )
        return {"activation": result.__dict__, "reasoning": output["reasoning"]}

    # --- run: tool-use loop (model) or fixed sequence (fallback) -----------------
    def run(self, ctx: dict, *, offline: bool = False) -> AgentTrace:
        start = time.time()
        trace = AgentTrace(agent=self.name)
        try:
            with dsp_gateway.mcp_client() as client:
                tools = client.list_tools_sync()
                try:
                    if offline:
                        raise models.ModelUnavailable("offline mode")
                    calls, reasoning = self._run_model(ctx, tools)
                    trace.model_id = models.MODELS[self.model_key]
                except Exception as exc:  # noqa: BLE001 - model trouble: same tools, fixed order
                    calls, reasoning = self._run_fixed(ctx, client)
                    trace.source, trace.fallback_reason = "fallback", str(exc)[:300]
            output = self.validate({"calls": calls, "reasoning": reasoning}, ctx)
        except Exception as exc:  # noqa: BLE001 - gateway unreachable: report, never stall the run
            failed = ActivationResult(str(uuid.uuid4()), f"FAILED: DSP tools unavailable ({exc})"[:300],
                                      [], "live") if self.mode == "launch" else \
                ActivationResult(**{**self.existing, "status": f"UPDATE_FAILED: DSP tools unavailable ({exc})"[:300]})
            output = {"activation": failed.__dict__, "reasoning": f"DSP tools unavailable: {exc}"}
            trace.source, trace.fallback_reason = "fallback", str(exc)[:300]
        for st in output["activation"]["steps"][len(self.existing.get("steps", [])):]:
            if self.on_step:
                self.on_step(st["step"], st)
        trace.output = output
        trace.reasoning = output["reasoning"]
        trace.duration_s = round(time.time() - start, 2)
        return trace

    def _run_model(self, ctx: dict, tools) -> tuple[list, str]:
        agent = models.strands_agent(model=self.model_key, system=self.system_prompt(), tools=tools)
        reply = str(agent(self.build_prompt(ctx))).strip()
        return self._calls_from_messages(agent.messages), reply

    @staticmethod
    def _calls_from_messages(messages) -> list:
        """[(tool, args, result_dict)] in call order, read back from the conversation."""
        uses, calls = {}, []
        for msg in messages:
            for block in msg.get("content", []):
                if "toolUse" in block:
                    tu = block["toolUse"]
                    uses[tu["toolUseId"]] = (dsp_gateway.tool_name(tu["name"]), tu.get("input") or {})
                elif "toolResult" in block:
                    tr = block["toolResult"]
                    tool, args = uses.get(tr["toolUseId"], ("unknown", {}))
                    result = dsp_gateway.parse_result(tr.get("content"))
                    if tr.get("status") == "error" and not result:
                        result = {"ok": False, "error": str(tr.get("content"))[:300]}
                    calls.append((tool, args, result))
        return calls

    def _run_fixed(self, ctx: dict, client) -> tuple[list, str]:
        def call(tool: str, args: dict) -> dict:
            res = client.call_tool_sync(uuid.uuid4().hex, f"dsp___{tool}", args)
            result = dsp_gateway.parse_result(res.get("content"))
            calls.append((tool, args, result or {"ok": False, "error": "empty tool result"}))
            return calls[-1][2]

        calls: list = []
        brief, image = ctx["brief"], ctx.get("_dsp_image")
        if self.mode == "update":
            call("attach_display_creative", {
                **self._image_args(ctx), "ad_group_id": self.existing["ad_group_id"],
                **({"replace_creative_id": self.existing["creative_id"]} if self.existing.get("creative_id") else {})})
            return calls, "Deterministic update: attached the regenerated image to the existing ad group."

        # Ask the DSP for its own category id, as the model does, and generate a
        # stand-in only when the search finds nothing.
        found = call("search_product_categories", {"query": brief.product_category.replace("_", " ")})
        category = (next((c["id"] for c in found.get("categories", [])), None)
                    or generated_category_id(brief.product_category))
        kpi = OBJECTIVE_TO_KPI.get(brief.objective, "REACH")
        camp = call("create_campaign", {
            "idempotency_key": self._key(ctx, "campaign"), "campaign_name": brief.brand_name,
            "budget_usd": self._budget(ctx), "kpi": kpi, "duration_days": brief.duration_weeks * 7,
            "product_category_ids": [category]})
        if camp.get("ok") and image:
            call("attach_display_creative", {**self._image_args(ctx), "ad_group_id": camp["ad_group_id"]})
        return calls, (f"Deterministic activation: category {category} for {brief.product_category}, "
                       f"KPI {kpi} for objective {brief.objective}.")

    # --- helpers -----------------------------------------------------------------
    def _image_args(self, ctx: dict) -> dict:
        image = ctx["_dsp_image"]
        return {"idempotency_key": self._key(ctx, "creative"), "image_s3_uri": image["s3_uri"],
                "width": image["width"], "height": image["height"],
                "creative_name": self._creative_name(ctx)}

    def _key(self, ctx: dict, what: str) -> str:
        """Idempotency keys: one campaign per run; one creative per (image version, variant),
        so re-picking a variant on the same image creates a new creative instead of
        replaying the previous one."""
        run_id = ctx.get("_run_id", "run")
        if what == "campaign":
            return f"{run_id}:{what}"
        return f"{run_id}:{what}:v{self.image_version}:{self._variant(ctx)[1]}"

    @staticmethod
    def _budget(ctx: dict) -> float:
        allocations = ctx["media_buyer"].get("allocations") or []
        return float(sum(a.get("budget_usd", 0) for a in allocations) or ctx["brief"].total_budget_usd)

    @staticmethod
    def _variant(ctx: dict) -> tuple[dict, str, str]:
        """(variant dict, angle id, angle label) for the variant the user picked (default: first)."""
        creative, pick = ctx["creative"], ctx.get("_selected_variant", 0)
        variants = creative.get("variants") or []
        chosen = variants[pick] if 0 <= pick < len(variants) else creative
        angle_id = str(chosen.get("angle_id") or f"variant{pick + 1}").lower()
        label = str(chosen.get("angle") or angle_id.capitalize())
        return chosen, angle_id, label

    def _creative_name(self, ctx: dict) -> str:
        """What the DSP console shows: brand, variant, version and time, then the headline.
        Capped at 90 characters (the tools Lambda prefixes the account id after that)."""
        chosen, _angle_id, label = self._variant(ctx)
        brand = ctx["brief"].brand_name[:30]
        headline = str(chosen.get("headline") or "Creative").strip()
        name = f"{brand} - {label} v{self.image_version} {self.stamp} - {headline}"
        return name[:90].rstrip(" -")
