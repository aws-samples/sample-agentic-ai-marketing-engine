#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Lab 1: run the marketing engine end-to-end.

    python run_engine.py                          # uses config/campaign.yaml, live Bedrock
    python run_engine.py --offline                # deterministic fallbacks, no AWS needed
    python run_engine.py --style bold --tone urgent --direction "neon city vibes"
    python run_engine.py --no-images              # skip the creative image (Stable Image; on by default)
    python run_engine.py --no-activate            # skip the DSP launch step

The terminal prints a summary (plan, first creative variant, forecast, activation);
the engine UI is where the three variants, the image and the Optimizer live.
"""

from __future__ import annotations

import argparse

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from marketing_engine.activation import ActivationResult
from marketing_engine.brief import load_brief
from marketing_engine.pipeline import run_pipeline

console = Console()

STAGE_LABELS = {
    "data_synthesis": "Data Synthesis - context data for a custom topic",
    "planner": "Planner - audience analysis & KPI targets",
    "media_buyer": "Media Buyer - budget allocation under constraints",
    "analyst": "Analyst - scenarios, risks, opportunities",
    "creative": "Creative - brand-grounded messaging",
    "activation": "Activation - campaign launch on the DSP",
}


def on_stage(name: str, trace) -> None:
    if name.startswith("dsp:"):
        step = trace or {}
        console.print(f"   [cyan]→ {name[4:]}[/cyan] [green]{step.get('status', '')}[/green] {step.get('id', '')}")
        return
    if trace is None:
        console.print(f"[bold]{STAGE_LABELS.get(name, name)}[/bold] ...")
    elif isinstance(trace, ActivationResult):
        # The in-process DSP simulation reports a result, not an agent trace.
        console.print(f"   done ({trace.mode}, {len(trace.steps)} steps)")
    else:
        src = "[green]model[/green]" if trace.source == "model" else "[yellow]fallback[/yellow]"
        console.print(f"   done in {trace.duration_s}s ({src})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign", default="config/campaign.yaml")
    ap.add_argument("--offline", action="store_true", help="no model calls; deterministic fallbacks")
    ap.add_argument("--style", default="minimalist", help="creative style: minimalist|bold|premium|playful")
    ap.add_argument("--tone", default="conversational", help="tone of voice")
    ap.add_argument("--direction", default="", help="extra free-text creative direction")
    ap.add_argument("--images", action=argparse.BooleanOptionalAction, default=True,
                    help="generate creative image with Stable Image (default on; --no-images to skip)")
    ap.add_argument("--no-activate", action="store_true")
    ap.add_argument("--reasoning", action="store_true", help="print full agent reasoning traces")
    ap.add_argument("--add-agent", action="append", default=[], metavar="SPEC",
                    help="wire in a stretch agent: compliance | localization:de-DE (repeatable)")
    args = ap.parse_args()

    from marketing_engine.agents.extras import from_cli_spec
    extra_agents = [from_cli_spec(s) for s in args.add_agent]

    brief = load_brief(args.campaign)
    console.print(Panel(
        f"[bold]{brief.brand_name}[/bold] — {brief.description}\n"
        f"Objective: {brief.objective} · Budget: ${brief.total_budget_usd:,} · "
        f"{brief.duration_weeks} weeks · Channels: {', '.join(brief.channels)}",
        title="Campaign Brief", border_style="blue",
    ))

    result = run_pipeline(
        brief, offline=args.offline, creative_style=args.style, creative_tone=args.tone,
        creative_direction=args.direction, activate=not args.no_activate,
        extra_agents=extra_agents, on_stage=on_stage,
        image_out="out/creative.png" if args.images and not args.offline else None,
    )

    # --- allocation table -----------------------------------------------------------
    mb = result.trace("media_buyer").output
    table = Table(title="Budget Allocation", show_lines=False)
    for col in ("Channel", "Share", "Budget", "Rationale"):
        table.add_column(col)
    for a in mb["allocations"]:
        table.add_row(a["channel"], f"{a['share']:.0%}", f"${a['budget_usd']:,.0f}",
                      a["rationale"][:70] + ("…" if len(a["rationale"]) > 70 else ""))
    console.print(table)

    # --- creative -------------------------------------------------------------------
    cr = result.trace("creative").output
    console.print(Panel(
        f"[bold]{cr['headline']}[/bold]\n{cr['tagline']}\n\n[dim]image prompt:[/dim] {cr['image_prompt']}",
        title="Creative", border_style="magenta",
    ))
    if result.image_path:
        console.print(f"[magenta]🎨 image saved:[/magenta] {result.image_path}")
    elif result.image_error:
        console.print(f"[yellow]image generation unavailable: {result.image_error}[/yellow]")

    # --- scenarios ------------------------------------------------------------------
    an = result.trace("analyst").output
    sc = an["scenarios"]
    console.print(Panel(
        "\n".join(f"[bold]{k}[/bold]: ROAS {v['roas']} → ${v['revenue_usd']:,.0f} — {v['note']}"
                  for k, v in sc.items()),
        title="Forecast Scenarios", border_style="green",
    ))

    # --- stretch agents ---------------------------------------------------------
    for spec, agent in zip(args.add_agent, extra_agents):
        out = result.trace(agent.name).output
        if agent.name == "compliance":
            icon = {"pass": "✅", "warn": "⚠️", "block": "⛔"}.get(out.get("status"), "❓")
            body = f"{icon} status: [bold]{out.get('status')}[/bold]"
            for f in out.get("findings", []):
                body += f"\n • {f['issue']}: \"{f['text'][:60]}…\" → {f['suggestion']}"
        else:
            from rich.markup import escape
            body = f"[bold]{escape(out.get('headline', ''))}[/bold]\n{escape(out.get('tagline', ''))}"
            if out.get("imagery_notes"):
                body += f"\n[dim]imagery: {escape(out['imagery_notes'])}[/dim]"
        console.print(Panel(body, title=f"🧩 {agent.name} ({spec})", border_style="yellow"))

    if result.activation:
        console.print(Panel(
            f"campaign [bold]{result.activation.dsp_campaign_id}[/bold] is "
            f"[bold green]{result.activation.status}[/bold green] "
            f"({len(result.activation.steps)} DSP API calls)",
            title="Activation", border_style="cyan",
        ))

    if args.reasoning:
        for t in result.traces:
            console.print(Panel(t.reasoning, title=f"🧠 {t.agent} reasoning ({t.source})", border_style="dim"))

    path = result.save()
    console.print(f"\n[dim]full result saved → {path} · total {result.duration_s}s[/dim]")
    console.print("[dim]next: tweak config/campaign.yaml or brand guidelines and re-run — "
                  "or run the optimizer:  python run_optimizer.py[/dim]")


if __name__ == "__main__":
    main()
