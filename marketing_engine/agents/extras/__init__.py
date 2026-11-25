# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Extra agents (Lab 3): drop a file in this folder and it appears in the engine.

Discovery contract:
- Every .py file here (not starting with "_") is scanned on each request.
- Any PipelineAgent subclass with a class-level `name` is registered.
- Modules are re-imported on every scan, so editing prompts takes effect on the
  next run with no server restart.

Lab 3 flow: copy _template.py to my_agent.py, edit two prompts,
reload the browser tab. That's the whole integration.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import sys
from pathlib import Path

from ..base import PipelineAgent

_PKG = __name__
_DIR = Path(__file__).parent


def discover() -> dict[str, type[PipelineAgent]]:
    """Scan this folder and return {agent_name: agent_class}, freshly imported."""
    registry: dict[str, type[PipelineAgent]] = {}
    for info in pkgutil.iter_modules([str(_DIR)]):
        if info.name.startswith("_"):
            continue
        mod_name = f"{_PKG}.{info.name}"
        try:
            if mod_name in sys.modules:
                module = importlib.reload(sys.modules[mod_name])
            else:
                module = importlib.import_module(mod_name)
        except Exception as exc:  # noqa: BLE001 - a broken agent file must not kill the engine
            print(f"[extras] skipping {info.name}: {exc}")
            continue
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if (issubclass(cls, PipelineAgent) and cls is not PipelineAgent
                    and cls.__module__ == mod_name and getattr(cls, "name", None)):
                # The registry is keyed by the class's `name`, and files are scanned
                # alphabetically: a second file reusing a name would silently win.
                # Say so, because the symptom (the "wrong" agent running) is confusing.
                if cls.name in registry:
                    print(f"[extras] WARNING: {info.name}.py reuses agent name '{cls.name}' "
                          f"(already defined in {registry[cls.name].__module__}); "
                          f"the later file wins. Give each agent class a unique `name`.")
                registry[cls.name] = cls
    return registry


def describe() -> list[dict]:
    """Agent catalog for the UI: name, description (first docstring line), options."""
    out = []
    for name, cls in sorted(discover().items()):
        doc = (cls.__doc__ or "").strip().splitlines()
        out.append({
            "id": name,
            "label": name.replace("_", " ").title(),
            "description": doc[0] if doc else "",
            "options": getattr(cls, "ui_options", None),  # e.g. localization markets
        })
    return out


def create(agent_id: str, option: str | None = None) -> PipelineAgent:
    """Instantiate a discovered agent, passing the single UI option if it takes one."""
    cls = discover().get(agent_id)
    if cls is None:
        raise ValueError(f"unknown extra agent '{agent_id}' (available: {sorted(discover())})")
    if option and "option" in inspect.signature(cls.__init__).parameters:
        return cls(option=option)
    return cls()


def from_cli_spec(spec: str) -> PipelineAgent:
    """'compliance' -> ComplianceAgent() / 'localization:ja-JP' -> LocalizationAgent(option='ja-JP')"""
    kind, _, arg = spec.partition(":")
    return create(kind, arg or None)
