# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Creative Agent (step 3b, parallel with Analyst): brand-grounded messaging and
image prompts. Editing data/brand_guidelines/<brand>.md changes everything this
agent produces -- that's the Track B lever.

Image generation (Stable Image on Bedrock) is opt-in via --images to keep runs
fast and frugal; the creative brief + image prompts are the primary artifact.

The agent produces THREE copy variants (Aspirational / Rational / Playful) that
share a single image -- the "wow" moment on the Creative tab is the A/B/C
carousel where users pick a winner. The image aspect ratio is derived from
the top-allocated channel so a Video-heavy plan renders 16:9 (TV frame), a
Social-heavy plan renders 9:16 (phone frame), etc.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .base import PipelineAgent

GUIDELINES_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "brand_guidelines"

STYLE_PRESETS = {
    "minimalist": "clean minimal aesthetic, generous negative space",
    "bold": "high-contrast bold graphic aesthetic, dramatic scale",
    "premium": "luxurious refined aesthetic, rich textures, soft studio light",
    "playful": "vibrant playful aesthetic, energetic composition",
}

# Style shapes the headline flavor even in the deterministic fallback so a
# style change is visibly reflected without needing the LLM. Applied as a
# short tail phrase after the angle-based headline.
STYLE_HEADLINE_TAIL = {
    "minimalist": "less, better",
    "bold": "no compromise",
    "premium": "refined by design",
    "playful": "with a wink",
}

# Tone shapes the tagline suffix. Adding a distinct sentence per tone makes
# tone changes land on the visible copy even in fallback mode.
TONE_TAGLINE_SUFFIX = {
    "conversational": "Made with you in mind.",
    "professional": "Engineered for measurable performance.",
    "urgent": "Available now, before it's gone.",
    "inspirational": "Rise to the moment.",
}

# Three canonical creative angles the agent explores in parallel. The user picks
# one via the "Pick this variant" HITL button on the Creative tab.
ANGLES = [
    {
        "id": "aspirational",
        "label": "Aspirational",
        "brief": (
            "emotional and lifestyle-driven; sell the transformation and the "
            "feeling of using the product; poetic short-line copy"
        ),
        "cta": "Discover more",
    },
    {
        "id": "rational",
        "label": "Rational",
        "brief": (
            "benefit-led and specific; lead with concrete claims the brand can back "
            "up; confident, direct, no fluff"
        ),
        "cta": "Learn more",
    },
    {
        "id": "playful",
        "label": "Playful",
        "brief": (
            "witty and unexpected; a hook that surprises, then a warm payoff; "
            "conversational voice, light rhythm"
        ),
        "cta": "Get yours",
    },
]

# Tuned per-preset scene descriptions. All subjects are anchored in the UPPER
# two-thirds of the composition so the bottom-third text band doesn't cover the
# hero product. The "empty bottom" phrase reinforces this to SD3.5.
PRESET_SCENES = {
    "lumina-skincare": (
        "dewy glass serum bottle positioned in the upper two-thirds of the frame on a "
        "pastel lavender surface, soft natural window light, sprigs of lavender arranged "
        "around the bottle, clean uncluttered pastel space in the bottom third of the image"
    ),
    "trailpeak": (
        "adventure backpack and paddle board as the hero subjects in the upper two-thirds "
        "of the composition, misty lakeshore at golden hour, forest green and granite "
        "tones, high horizon line kept above the bottom third, calm empty water and shore "
        "along the lower portion"
    ),
    "voltedge": (
        "matte black gaming headset as the hero in the upper two-thirds of the frame on a "
        "dark desk, electric violet rim lighting, volt green LED accents, shallow depth of "
        "field, subtle light trails fading into empty dark space along the bottom third"
    ),
    "city-lights-marathon": (
        "night city skyline as the hero in the upper two-thirds of the frame, glowing "
        "route markers and light trails, midnight navy sky, neon coral wayfinding banners, "
        "quiet empty asphalt street in the bottom third"
    ),
}

# Reusable composition rule appended to every image prompt (model + fallback).
# SD3.5 responds well to explicit spatial phrasing; keep the words concrete.
COMPOSITION_RULE = (
    "hero subject anchored in the upper two-thirds of the frame, bottom third kept "
    "visually empty or with minimal soft background to leave space for a text overlay"
)

# Which device frame to render for each channel + the SD3.5 aspect ratio.
# Ordered by "how visual does this channel deserve to be" -- when the top-allocated
# channel maps into this table we render that context; ties broken by list order.
CHANNEL_CONTEXTS = {
    "Video": {"aspect": "9:16", "frame": "phone"},
    "Social": {"aspect": "9:16", "frame": "phone"},
    "CTV": {"aspect": "16:9", "frame": "tv"},
    "Display": {"aspect": "16:9", "frame": "banner"},
    "Search": {"aspect": "1:1", "frame": "feed"},
    "Audio": {"aspect": "1:1", "frame": "feed"},
}


def load_guidelines(brand_slug: str) -> str:
    path = GUIDELINES_DIR / f"{brand_slug}.md"
    if not path.exists():
        path = GUIDELINES_DIR / "custom.md"
    return path.read_text()


def parse_palette(guidelines: str) -> list[str]:
    """Extract hex colors from the Palette: line so the frontend can render swatches."""
    for line in guidelines.splitlines():
        if "Palette:" in line:
            return re.findall(r"#[0-9A-Fa-f]{6}", line)
    return []


def parse_hard_rules(guidelines: str) -> list[str]:
    """Extract hard-rule bullets from the ## Hard Rules section for badges."""
    lines = guidelines.splitlines()
    rules, in_section = [], False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("##"):
            in_section = "hard rules" in stripped.lower()
            continue
        if in_section and stripped.startswith(("-", "*")):
            rules.append(stripped.lstrip("-* ").strip())
    return rules


def pick_context(allocations: list[dict]) -> dict:
    """Choose the aspect ratio + device frame from the largest allocation."""
    if not allocations:
        return {"aspect": "1:1", "frame": "feed", "channel": "Feed"}
    top = max(allocations, key=lambda a: a.get("share", 0))
    ctx = CHANNEL_CONTEXTS.get(top["channel"], {"aspect": "1:1", "frame": "feed"})
    return {**ctx, "channel": top["channel"]}


class CreativeAgent(PipelineAgent):
    name = "creative"

    def __init__(self, style: str = "minimalist", tone: str = "conversational", direction: str = "",
                 *, selected_variant: int = 0, previous: dict | None = None):
        self.style = style
        self.tone = tone
        self.direction = direction
        # Which angle drives the image prompt and the copy that reaches the DSP
        # (0 = Aspirational). A regeneration passes the user's pick so the new
        # picture matches the card they chose, not always the first one.
        self.selected_variant = selected_variant
        # On a regeneration: the output being replaced, so the reasoning can say
        # what changed instead of repeating the first run's template.
        self.previous = previous

    # --- variant-specialized system prompt ----------------------------------------
    def system_prompt(self) -> str:
        return (
            "You are the Creative agent producing ONE variant of a channel campaign. "
            "You write ad copy and an image generation prompt, strictly following the "
            "brand guidelines provided (palette, composition rules, hard rules like "
            "'no human faces'). Return JSON with keys: "
            '"headline" (<= 6 words, punchy), '
            '"tagline" (one supporting sentence), '
            '"channel_copy" (map channel -> 1-2 sentence ad copy), '
            '"cta" (2-4 word call to action; may reuse the suggested CTA), '
            '"image_prompt" (single text-to-image prompt honoring the guidelines; '
            "describe only what SHOULD appear -- never phrase exclusions here; "
            "ALWAYS compose the shot with the hero subject in the UPPER TWO-THIRDS of "
            "the frame and the BOTTOM THIRD deliberately empty or minimal, because a "
            "text overlay will sit in the bottom third of the rendered ad), "
            '"image_negative_prompt" (comma-separated things that must NOT appear, '
            "derived from the brand hard rules, e.g. people, faces), "
            '"reasoning" (3-4 sentences on how the brand voice, target segment and '
            "angle shaped the copy).")

    def _variant_prompt(self, ctx: dict, angle: dict) -> str:
        brief = ctx["brief"]
        guidelines = ctx["_guidelines"]
        channels = [a["channel"] for a in ctx["media_buyer"]["allocations"]]
        segment = ctx["planner"]["segments"][0]["age_group"]
        return (
            f"Brand: {brief.brand_name}. Campaign: {brief.description}. "
            f"Objective: {brief.objective}. Target segment: {segment}. "
            f"Channels: {channels}.\n"
            f"Requested style: {STYLE_PRESETS.get(self.style, self.style)}. "
            f"Tone of voice: {self.tone}. Extra direction: {self.direction or 'none'}.\n"
            f"CREATIVE ANGLE for this variant: {angle['label']} -- {angle['brief']}. "
            f"Suggested CTA: {angle['cta']}.\n\n"
            f"BRAND GUIDELINES (must be followed exactly):\n{guidelines}\n\n"
            "Produce ONE creative variant matching the angle."
        )

    # NOTE: the base class calls system_prompt/build_prompt/fallback for a single
    # LLM roundtrip. For variants we override run() below and call the model 3x
    # in parallel. build_prompt() is kept for compatibility (used by single-shot
    # regen tests and by the single-variant fallback path).
    def build_prompt(self, ctx: dict) -> str:
        return self._variant_prompt(ctx, ANGLES[0])

    def fallback(self, ctx: dict) -> dict:
        """Deterministic single variant. Used when the model is unavailable per angle."""
        return self._fallback_variant(ctx, ANGLES[0])

    def _fallback_variant(self, ctx: dict, angle: dict) -> dict:
        brief = ctx["brief"]
        guidelines = ctx.get("_guidelines", load_guidelines(brief.brand_slug))
        palette_line = next((ln for ln in guidelines.splitlines() if "Palette:" in ln), "")
        channels = [a["channel"] for a in ctx["media_buyer"]["allocations"]]
        segment = ctx["planner"]["segments"][0]["age_group"]
        name = brief.brand_name
        angle_headlines = {
            "aspirational": f"{name}: made for what's next",
            "rational": f"{name}: results you can measure",
            "playful": f"Hey {segment}, meet {name}",
        }
        angle_taglines = {
            "aspirational": brief.description.split(":")[0],
            "rational": f"Built for {segment} who want proof, not promises",
            "playful": f"The {brief.product_category.replace('_', ' ')} pick you'll actually stick with",
        }
        style_tail = STYLE_HEADLINE_TAIL.get(self.style, "")
        tone_suffix = TONE_TAGLINE_SUFFIX.get(self.tone, "")
        # Compose so a change to style OR tone deterministically changes the
        # rendered copy in fallback mode (otherwise the whole regen appears
        # to do nothing when Bedrock is unreachable).
        headline = angle_headlines[angle["id"]]
        if style_tail:
            headline = f"{headline} — {style_tail}"
        tagline = angle_taglines[angle["id"]]
        if tone_suffix:
            tagline = f"{tagline}. {tone_suffix}"
        return {
            "headline": headline,
            "tagline": tagline,
            "channel_copy": {
                ch: f"{name} - {brief.description}. See why {segment} audiences "
                    f"are switching. ({ch} placement, {self.tone} tone, {self.style} style)"
                for ch in channels
            },
            "cta": angle["cta"],
            "image_prompt": (
                f"Advertising hero image for {name}: "
                f"{PRESET_SCENES.get(brief.brand_slug, f'product hero shot, {brief.description}')}, "
                f"{STYLE_PRESETS.get(self.style, self.style)}, {palette_line.strip()}, "
                f"{self.direction + ', ' if self.direction else ''}"
                f"{COMPOSITION_RULE}, professional advertising photography"
            ),
            "image_negative_prompt": "people, person, human, faces, hands, text, watermark, logo",
            "reasoning": (
                f"Deterministic {angle['label']} variant tuned to the '{self.style}' style "
                f"and '{self.tone}' tone; grounded in the brand palette and '{segment}' "
                f"audience; hard rules (no faces) enforced via the negative prompt."
            ),
        }

    def _run_one_variant(self, ctx: dict, angle: dict, offline: bool) -> dict:
        """Call the model (or fallback) once for a single angle. Returns raw variant dict."""
        from .. import models
        import time

        start = time.time()
        reason = ""
        if offline:
            out = self._fallback_variant(ctx, angle)
            source, reason = "fallback", "offline mode"
        else:
            try:
                out = models.complete_json(
                    self.system_prompt(), self._variant_prompt(ctx, angle),
                    model=self.model_key,
                )
                source = "model"
            except models.ModelUnavailable as exc:
                out = self._fallback_variant(ctx, angle)
                source, reason = "fallback", str(exc)
        out["angle"] = angle["label"]
        out["angle_id"] = angle["id"]
        out["_source"] = source
        out["_reason"] = reason
        out["_duration_s"] = round(time.time() - start, 2)
        return out

    # --- multi-variant override of PipelineAgent.run -------------------------------
    def run(self, ctx: dict, *, offline: bool = False):
        """Fan out three variants in parallel, then compose the aggregate trace.

        The selected variant (self.selected_variant; 0 = Aspirational on a first run)
        drives the shared image prompt and the top-level fields consumed by
        activation.py.
        """
        import time
        from .. import models
        from .base import AgentTrace

        started = time.time()
        # Preload guidelines once for all variants.
        brief = ctx["brief"]
        ctx["_guidelines"] = load_guidelines(brief.brand_slug)

        # 3 parallel model calls (Claude Sonnet is fine at this concurrency;
        # each call is ~2-4s so total is bounded by the slowest).
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(self._run_one_variant, ctx, a, offline) for a in ANGLES]
            variants = [f.result() for f in futures]

        # Determine aggregate source: "model" only if ALL variants came from the model.
        sources = {v["_source"] for v in variants}
        agg_source = "model" if sources == {"model"} else "fallback"
        # First non-empty reason explains the badge (all three usually fail alike).
        agg_reason = next((v["_reason"] for v in variants if v.get("_reason")), "")

        # Aspect ratio + device context from the media buyer's top channel.
        context = pick_context(ctx["media_buyer"]["allocations"])
        palette = parse_palette(ctx["_guidelines"])
        hard_rules = parse_hard_rules(ctx["_guidelines"])

        # Selected variant drives the top-level legacy fields (activation.py reads these).
        pick = self.selected_variant if 0 <= self.selected_variant < len(variants) else 0
        selected = variants[pick]
        # Union of channel_copy across variants -- the "selected" channel_copy first,
        # so activation gets the right one, but the UI can display all three.
        output = {
            # Legacy top-level fields (backwards compat with activation.py)
            "headline": selected["headline"],
            "tagline": selected["tagline"],
            "channel_copy": selected["channel_copy"],
            "cta": selected["cta"],
            "image_prompt": selected["image_prompt"],
            "image_negative_prompt": selected["image_negative_prompt"],
            # Variant carousel
            "variants": [
                {k: v for k, v in var.items() if not k.startswith("_")}
                for var in variants
            ],
            "selected_variant": pick,
            # Device frame + aspect
            "image_aspect": context["aspect"],
            "channel_context": context["frame"],
            "top_channel": context["channel"],
            # Brand DNA strip
            "palette": palette,
            "hard_rules": hard_rules,
            "style": self.style,
            "tone": self.tone,
            # Reasoning (aggregate)
            "reasoning": self._aggregate_reasoning(variants, context, pick),
        }
        output = self.validate(output, ctx)

        trace = AgentTrace(
            agent=self.name,
            source=agg_source,
            model_id=models.MODELS[self.model_key] if agg_source == "model" else "",
            duration_s=round(time.time() - started, 2),
            reasoning=str(output.get("reasoning", "")),
            output=output,
            fallback_reason=agg_reason,
        )
        return trace

    def _aggregate_reasoning(self, variants: list[dict], context: dict, pick: int) -> str:
        """One paragraph on the run as a whole, then each variant's own reasoning.

        A first run describes the brief; a regeneration says what changed (style,
        tone, direction) so the Agent thoughts panel does not repeat the first run's
        sentence after every click of Regenerate creative.
        """
        aspect = context["aspect"]
        channel = context["channel"]
        angles = ", ".join(v["angle"] for v in variants)
        if self.previous is None:
            lead = (
                f"Produced three copy variants ({angles}) in a {self.style} style with a "
                f"{self.tone} tone so the brief can be A/B tested."
            )
        else:
            changes = [f"{key} {self.previous.get(key)} -> {new}"
                       for key, new in (("style", self.style), ("tone", self.tone))
                       if self.previous.get(key) != new]
            if self.direction:
                changes.append(f"direction '{self.direction}'")
            what = ", ".join(changes) if changes else "the same style and tone (a fresh draft)"
            lead = (
                f"Regenerated all three variants ({angles}) with {what}: every headline, "
                f"tagline, channel copy and image prompt was rewritten."
            )
        selected = variants[pick]["angle"]
        per_variant = "\n".join(
            f"- {v['angle']}: \"{v['headline']}\" - {v.get('reasoning') or 'no reasoning returned'}"
            for v in variants
        )
        return (
            f"{lead} The {selected} variant is selected: its image prompt drives the picture, "
            f"rendered at {aspect} to match the top-allocated channel ({channel}).\n{per_variant}"
        )

    # --- brand-safety verifier (same intent as before, applied to all variants) ----
    def validate(self, output: dict, ctx: dict) -> dict:
        # Ensure the no-faces rule survives the model in every variant's negative
        # prompt. Enforced only in NEGATIVE prompts (exclusions in the positive
        # prompt backfire: diffusion models draw what you mention).
        for var in output.get("variants", []):
            neg = var.get("image_negative_prompt", "") or ""
            for required in ("people", "faces"):
                if required not in neg.lower():
                    neg = f"{neg}, {required}" if neg else required
            var["image_negative_prompt"] = neg
        # Also fix the top-level (selected) negative prompt for activation-time image gen.
        neg = output.get("image_negative_prompt", "") or ""
        for required in ("people", "faces"):
            if required not in neg.lower():
                neg = f"{neg}, {required}" if neg else required
        output["image_negative_prompt"] = neg
        return output
