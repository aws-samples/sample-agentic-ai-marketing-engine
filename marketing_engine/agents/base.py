# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Agent base class: prompt -> model -> validated JSON, with a deterministic fallback.

The design is "fallback-first":
if the model call fails (throttle, outage, bad JSON) OR we're in offline mode,
the agent still produces a sensible, deterministic answer computed from the
historical data. The session never stalls on Bedrock.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from .. import models


@dataclass
class AgentTrace:
    """What the UI's 'show reasoning' affordance renders."""

    agent: str
    source: str = "model"          # "model" | "fallback"
    model_id: str = ""
    duration_s: float = 0.0
    reasoning: str = ""
    output: dict = field(default_factory=dict)
    tokens: int = 0
    fallback_reason: str = ""      # why source == "fallback" (empty when the model answered)


class PipelineAgent(ABC):
    name: str = "agent"
    model_key: str = "agent"       # key into models.MODELS

    @abstractmethod
    def system_prompt(self) -> str: ...

    @abstractmethod
    def build_prompt(self, ctx: dict) -> str:
        """Assemble the grounded prompt. ctx carries brief, data stats, upstream outputs."""

    @abstractmethod
    def fallback(self, ctx: dict) -> dict:
        """Deterministic output computed without a model."""

    def validate(self, output: dict, ctx: dict) -> dict:
        """Clamp/correct model output against hard business rules. Default: pass-through."""
        return output

    def run(self, ctx: dict, *, offline: bool = False) -> AgentTrace:
        start = time.time()
        trace = AgentTrace(agent=self.name)
        if offline:
            output = self.fallback(ctx)
            trace.source = "fallback"
            trace.fallback_reason = "offline mode"
        else:
            try:
                output = models.complete_json(
                    self.system_prompt(), self.build_prompt(ctx), model=self.model_key
                )
                trace.model_id = models.MODELS[self.model_key]
            except models.ModelUnavailable as exc:
                # Fallback-first, but never silently: the reason travels with the
                # trace so the UI badge can say WHY the model did not answer.
                output = self.fallback(ctx)
                trace.source = "fallback"
                trace.fallback_reason = str(exc)
        output = self.validate(output, ctx)
        trace.output = output
        trace.reasoning = str(output.get("reasoning", "(no reasoning returned)"))
        trace.duration_s = round(time.time() - start, 2)
        return trace
