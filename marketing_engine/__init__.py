# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Agentic AI Marketing Engine.

A deliberately small, readable multi-agent pipeline:
Planner -> Media Buyer -> (Analyst || Creative) -> Activation -> Optimizer (HITL loop).

Every agent is grounded in historical campaign data and brand guidelines, exposes its
reasoning, and degrades gracefully to a deterministic fallback when the model is
unavailable (which also powers `--offline` mode for dry runs).
"""

from __future__ import annotations

import os
from pathlib import Path

__version__ = "0.1.0"

# Per-account settings: .engine-env (KEY=VALUE lines) holds values only known per
# account (the DSP tools gateway URL and creatives bucket). The file is read on every
# lookup rather than once at import, so a value written while the engine runs is used
# on the next run. An explicit environment variable always wins over the file.
ENV_FILE = Path(__file__).resolve().parent.parent / ".engine-env"


def engine_env(key: str, default: str | None = None) -> str | None:
    """Return a per-account setting: os.environ first, then .engine-env, then default."""
    value = os.environ.get(key)
    if value:
        return value
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                if k.strip() == key and v.strip():
                    return v.strip()
    return default
