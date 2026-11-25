# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Model registry and LLM invocation layer.

Models this sample is configured for:
- Third-party LLMs: Claude Sonnet 5 (workhorse) + Claude Opus 5 (optimizer reasoning).
- First-party LLM: Nova 2 Lite (light/fast tasks, custom-topic data generation).
- Image: Stable Image family on Bedrock (single image generator).
- Global cross-Region inference (CRIS) profiles wherever supported.

Model IDs are centralized here so swapping a model (for example when capacity or
Regional availability changes) is a one-line change. Verify these IDs are
available in your account and Region before running.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)

REGION = os.environ.get("ENGINE_REGION", "us-west-2")

# --- Model registry (Global CRIS profile IDs where applicable) -------------------
MODELS = {
    # Workhorse for all pipeline agents.
    "agent": "global.anthropic.claude-sonnet-5",
    # Deeper reasoning for the optimizer's proposals.
    "optimizer": "global.anthropic.claude-opus-5",
    # Fast/cheap: custom-topic data synthesis, summaries.
    "light": "global.amazon.nova-2-lite-v1:0",
    # The single image generator (Stable Image family).
    "image": "stability.sd3-5-large-v1:0",
}

# Output budget per call. 4096 leaves headroom for the Creative agent's three
# variants (a test run showed 2000 truncating its JSON, which silently sent every
# run to the fallback); still a deliberately low budget to keep cost and latency down.
MAX_TOKENS = 4096


class ModelUnavailable(Exception):
    """Raised when a model call fails; callers fall back to deterministic output."""


@dataclass
class LLMResponse:
    text: str
    model_id: str
    input_tokens: int = 0
    output_tokens: int = 0


def _bedrock_client():
    import boto3

    return boto3.client("bedrock-runtime", region_name=REGION)


def strands_agent(*, model: str = "agent", system: str = "", temperature: float = 0.4, tools=None):
    """Build a Strands SDK Agent bound to one of our approved models.

    This is the engine's canonical way to create an agent -- Lab 3 calls it to wire
    new agents into the pipeline -- and the single place models are created.
    """
    from strands import Agent
    from strands.models import BedrockModel

    model_id = MODELS[model]
    params = {"model_id": model_id, "region_name": REGION, "max_tokens": MAX_TOKENS}
    if supports_temperature(model_id):
        params["temperature"] = temperature
    return Agent(
        model=BedrockModel(**params),
        system_prompt=system,
        tools=tools or [],
        callback_handler=None,  # quiet: the pipeline renders progress, not token streams
    )


def supports_temperature(model_id: str) -> bool:
    """Claude 5 models reject the `temperature` inference parameter (Bedrock returns
    ValidationException "temperature is deprecated for this model"), so it is only
    sent to models that still accept it. The `temperature` argument on
    strands_agent()/complete() stays for Lab 3 compatibility and is ignored for Claude 5."""
    return not re.search(r"anthropic\.claude-(sonnet|opus|haiku)-5", model_id)


def complete(system: str, user: str, *, model: str = "agent", temperature: float = 0.4) -> LLMResponse:
    """One-shot completion through a Strands agent (fresh agent per call: stateless)."""
    model_id = MODELS[model]
    try:
        agent = strands_agent(model=model, system=system, temperature=temperature)
        result = agent(user)
        usage = getattr(result.metrics, "accumulated_usage", {}) or {}
        return LLMResponse(
            text=str(result),
            model_id=model_id,
            input_tokens=usage.get("inputTokens", 0),
            output_tokens=usage.get("outputTokens", 0),
        )
    except Exception as exc:  # noqa: BLE001 - any client failure means "fall back"
        reason = _failure_reason(exc)
        logger.warning("model call failed (%s): %s", model_id, reason)
        raise ModelUnavailable(reason) from exc


def _failure_reason(exc: Exception) -> str:
    """Short, human-readable reason that ends up in the UI's fallback badge."""
    name = type(exc).__name__
    if "MaxTokens" in name:
        return f"output hit MAX_TOKENS={MAX_TOKENS} before the model finished (raise it in models.py)"
    if "Throttling" in name or "ThrottlingException" in str(exc):
        return "Bedrock throttled the request (ThrottlingException)"
    return f"{name}: {str(exc)[:200]}"


def complete_json(system: str, user: str, *, model: str = "agent") -> dict:
    """Completion that must return a single JSON object. Retries once on bad JSON."""
    suffix = "\n\nRespond with a single valid JSON object and nothing else."
    for attempt in range(2):
        resp = complete(system, user + suffix, model=model, temperature=0.2 if attempt else 0.4)
        try:
            raw = resp.text.strip()
            if raw.startswith("```"):
                raw = raw.strip("`")
                raw = raw[raw.index("{") :]
            return json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
        except (ValueError, IndexError):
            logger.warning("bad JSON from %s (attempt %d)", resp.model_id, attempt + 1)
    raise ModelUnavailable("model returned unparseable JSON twice")


DEFAULT_NEGATIVE_PROMPT = "people, person, human, faces, hands, text, watermark, logo"

# SD3.5 large supported aspect ratios (Bedrock docs). Anything outside this list
# is normalized to "1:1" so the API call never errors.
VALID_ASPECTS = {"16:9", "1:1", "21:9", "2:3", "3:2", "4:5", "5:4", "9:16", "9:21"}


def generate_image(
    prompt: str,
    *,
    out_path: str,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    aspect_ratio: str = "1:1",
) -> str:
    """Generate one creative image with Stable Image; returns the saved file path.

    Brand hard rules like "no humans" belong in negative_prompt: diffusion models
    treat the positive prompt as things to DRAW, so "no people" in the prompt can
    actually summon people. (Found the hard way during dry runs.)

    aspect_ratio is passed through to Stability so the top-allocated channel drives
    the shape of the creative (16:9 for Video/CTV, 9:16 for Social/Stories, etc).
    """
    import base64

    client = _bedrock_client()
    ratio = aspect_ratio if aspect_ratio in VALID_ASPECTS else "1:1"
    body = {
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "mode": "text-to-image",
        "aspect_ratio": ratio,
        "output_format": "png",
    }
    try:
        resp = client.invoke_model(modelId=MODELS["image"], body=json.dumps(body))
        payload = json.loads(resp["body"].read())
        image_b64 = payload["images"][0]
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(image_b64))
        return out_path
    except Exception as exc:  # noqa: BLE001
        raise ModelUnavailable(str(exc)) from exc
