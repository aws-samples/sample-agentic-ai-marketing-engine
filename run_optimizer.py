#!/usr/bin/env python3
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Track C: the weekly optimization loop with human-in-the-loop approvals.

    python run_optimizer.py                       # interactive approve/reject
    python run_optimizer.py --offline             # no model calls for reasoning
    python run_optimizer.py --auto approve        # non-interactive (CI / smoke tests)

Edit config/optimizer.yaml to change the guardrail thresholds, then re-run and
watch how aggressive vs conservative triggers change what the agent proposes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from marketing_engine.agents import OptimizerAgent
from marketing_engine.brief import load_brief
from marketing_engine.pipeline import run_pipeline
from marketing_engine.simulator import PerformanceSimulator

console = Console()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--campaign", default="config/campaign.yaml")
    ap.add_argument("--rules", default="config/optimizer.yaml")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--auto", choices=["approve", "reject"], help="non-interactive decisions")
    args = ap.parse_args()

    brief = load_brief(args.campaign)
    rules = yaml.safe_load(Path(args.rules).read_text())
    weeks = int(rules.get("simulation_weeks", brief.duration_weeks))

    # Plan silently (offline planning is fine here; the optimizer is the star).
    console.print("[dim]planning campaign (offline) to get the allocation baseline...[/dim]")
    result = run_pipeline(brief, offline=True, activate=False)
    plan = result.trace("media_buyer").output
    baseline_roas = float(result.trace("planner").output["kpi_targets"]["roas"])

    sim = PerformanceSimulator(
        f"{brief.brand_name}:{brief.preset}", plan["allocations"], baseline_roas,
        weeks=brief.duration_weeks,
    )
    optimizer = OptimizerAgent(rules)
    console.print(Panel(
        f"shift trigger [bold]{optimizer.shift_trigger:.0%}[/bold] · pause trigger "
        f"[bold]{optimizer.pause_trigger:.0%}[/bold] · max proposals/week "
        f"[bold]{optimizer.max_proposals}[/bold] · focus [bold]{optimizer.focus}[/bold]",
        title="Optimizer Rules", border_style="blue",
    ))

    approved = rejected = 0
    for week in range(1, weeks + 1):
        perf = sim.week(week)
        table = Table(title=f"Week {week} — actual vs forecast")
        for col in ("Channel", "Forecast", "Actual", "Δ%", "ROAS"):
            table.add_column(col, justify="right")
        for p in sorted(perf, key=lambda p: p.delta_pct):
            color = "red" if p.delta_pct < -20 else ("yellow" if p.delta_pct < 0 else "green")
            table.add_row(p.channel, f"${p.forecast_usd:,.0f}", f"${p.actual_usd:,.0f}",
                          f"[{color}]{p.delta_pct:+.1f}%[/{color}]", f"{p.roas:.2f}")
        console.print(table)

        proposals = optimizer.propose(week, perf, offline=args.offline)
        if not proposals:
            console.print("[dim]optimizer: no guardrail triggered this week — no proposal.[/dim]\n")
            continue

        for prop in proposals:
            desc = (f"pause [bold]{prop['channel']}[/bold]" if prop["type"] == "pause_channel"
                    else f"shift [bold]${prop['amount_usd']:,.0f}[/bold] "
                         f"{prop['from_channel']} → {prop['to_channel']}")
            console.print(Panel(
                f"{desc}\n[dim]{prop['trigger']}[/dim]\n\n{prop['reasoning']}",
                title=f"🤖 Optimizer proposal (week {week})", border_style="yellow",
            ))
            if args.auto:
                decision = args.auto
                console.print(f"[dim]--auto: {decision}[/dim]")
            else:
                decision = "approve" if console.input(
                    "[bold]Approve this proposal? \\[y/N][/bold] ").strip().lower() in ("y", "yes") else "reject"
            if decision == "approve":
                sim.apply_action(prop)
                approved += 1
                console.print("[green]✅ approved — next week's allocation updated[/green]\n")
            else:
                rejected += 1
                console.print("[red]❌ rejected — allocation unchanged, agent keeps monitoring[/red]\n")

    console.print(Panel(
        f"{weeks} weeks simulated · [green]{approved} approved[/green] · [red]{rejected} rejected[/red]\n"
        "Try different thresholds in config/optimizer.yaml: 0.10 = aggressive, 0.30 = conservative.",
        title="Optimization Summary", border_style="cyan",
    ))


if __name__ == "__main__":
    main()
