#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Make every model the engine uses available in this account, then prove it works.

Run it once before your first live run; safe to re-run whenever a run shows
"fallback" badges:

    python scripts/bedrock_access.py            # agreements + one call per model
    python scripts/bedrock_access.py --no-smoke # agreements only

Why this exists: Anthropic and Stability models are AWS Marketplace listings. A
fresh account has no agreement for them, and Bedrock only creates one on the
FIRST invocation - which fails with AccessDenied while the subscription is
pending (a test run saw exactly that on 3 of 4 presets). Creating the
agreements explicitly and polling until each model reports AVAILABLE means the
first run is a real model run, not a fallback.

Never raises: every problem is printed as a WARN line, so one model's problem
doesn't hide the others.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketing_engine import models  # noqa: E402

# Only these providers are Marketplace listings; Amazon's own models need no agreement.
MARKETPLACE_PROVIDERS = ("anthropic.", "stability.")
POLL_SECONDS = 10
POLL_LIMIT_SECONDS = 180


def base_model_id(model_id: str) -> str:
    """Strip an inference-profile prefix: global.anthropic.x -> anthropic.x."""
    for prefix in ("global.", "us.", "eu.", "apac.", "jp.", "au.", "us-gov."):
        if model_id.startswith(prefix):
            return model_id[len(prefix):]
    return model_id


def availability(bedrock, model_id: str) -> dict:
    r = bedrock.get_foundation_model_availability(modelId=model_id)
    return {
        "agreement": r["agreementAvailability"]["status"],
        "agreement_error": r["agreementAvailability"].get("errorMessage", ""),
        "authorization": r["authorizationStatus"],
        "entitlement": r["entitlementAvailability"],
        "region": r["regionAvailability"],
    }


def ensure_agreement(bedrock, model_id: str) -> str:
    """Return 'available' or a WARN-worthy reason string."""
    state = availability(bedrock, model_id)
    if state["region"] != "AVAILABLE":
        return f"not offered in this region ({state['region']})"
    if state["agreement"] == "AVAILABLE" and state["entitlement"] == "AVAILABLE":
        return "available"
    if state["agreement"] != "AVAILABLE":
        if state["agreement"] == "ERROR":
            return f"agreement in ERROR: {state['agreement_error']}"
        offers = bedrock.list_foundation_model_agreement_offers(modelId=model_id).get("offers", [])
        if not offers:
            return "no Marketplace offer returned for this model"
        bedrock.create_foundation_model_agreement(modelId=model_id, offerToken=offers[0]["offerToken"])
        print(f"  created Marketplace agreement for {model_id}")
    deadline = time.time() + POLL_LIMIT_SECONDS
    while time.time() < deadline:
        # Deliberate wait between status checks, until the agreement is active or the deadline passes.
        time.sleep(POLL_SECONDS)  # nosemgrep
        state = availability(bedrock, model_id)
        if state["agreement"] == "AVAILABLE" and state["entitlement"] == "AVAILABLE":
            return "available"
        if state["agreement"] == "ERROR":
            # Typically the Anthropic first-time-use form is missing for the account.
            return f"agreement in ERROR: {state['agreement_error']}"
    return (f"still pending after {POLL_LIMIT_SECONDS}s "
            f"(agreement={state['agreement']}, entitlement={state['entitlement']})")


def smoke_test(key: str) -> str:
    """One cheap call through the engine's own code path; returns 'ok' or the error."""
    try:
        if key == "image":
            out_dir = Path(__file__).resolve().parent.parent / "out"
            out_dir.mkdir(exist_ok=True)
            models.generate_image("a single matte red cube on a white background",
                                  out_path=str(out_dir / "smoke-test.png"))
        else:
            resp = models.complete("You are terse.", "Reply with the single word OK.", model=key)
            if "OK" not in resp.text.upper():
                return f"unexpected reply: {resp.text.strip()[:80]}"
        return "ok"
    except models.ModelUnavailable as exc:
        return str(exc)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-smoke", action="store_true", help="skip the per-model test call")
    args = ap.parse_args()

    bedrock = boto3.client("bedrock", region_name=models.REGION)
    problems = 0
    print(f"checking model access in {models.REGION}")
    for key, model_id in models.MODELS.items():
        base = base_model_id(model_id)
        try:
            if base.startswith(MARKETPLACE_PROVIDERS):
                status = ensure_agreement(bedrock, base)
            else:
                state = availability(bedrock, base)
                status = ("available" if state["entitlement"] == "AVAILABLE"
                          else f"entitlement {state['entitlement']}")
        except Exception as exc:  # noqa: BLE001 - report, never abort
            status = f"{type(exc).__name__}: {str(exc)[:160]}"
        if status != "available":
            problems += 1
            print(f"WARN: model access for {key} ({model_id}): {status}")
        else:
            print(f"  {key}: {model_id} agreement OK")

    if not args.no_smoke:
        for key, model_id in models.MODELS.items():
            result = smoke_test(key)
            if result == "ok":
                print(f"  smoke test {key} ({model_id}): OK")
            else:
                problems += 1
                print(f"WARN: smoke test {key} ({model_id}) failed: {result}")
            # Deliberate 1-second pause between test calls, to stay well under any burst limit.
            time.sleep(1)  # nosemgrep

    if problems:
        print(f"WARN: {problems} model access problem(s); affected agents will use their fallbacks")
    else:
        print("all models available and answering")
    return 0


if __name__ == "__main__":
    sys.exit(main())
