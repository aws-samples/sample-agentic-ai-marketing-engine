// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  AlertTriangle, Brain, Info, Lightbulb, Sparkles, TrendingUp,
} from 'lucide-react';
import { colorFor } from './channelColors';
import { TypeWriter } from './TypeWriter';
import type { AgentResult } from './api';

/** Forecast tab: outcome projections + what could shift them.
 *
 * Design rules (agreed with user before build):
 *  - Two full-width cards, matching the PlanTab visual language.
 *  - No overlap with Plan (which shows the media plan itself), sidebar (which
 *    shows the inputs), or Optimizer (which shows simulated weekly performance).
 *  - Data-grounding line spells out how the numbers were computed so nobody
 *    thinks a trained ML model is doing the forecast (it isn't).
 */
export function ForecastTab({ analyst }: { analyst: AgentResult }) {
  const output = analyst.output;
  const scenarios = output.scenarios as {
    optimistic: Scenario; base: Scenario; pessimistic: Scenario;
  };
  const perChannel = (output.per_channel ?? []) as PerChannel[];
  const grounding = output.grounding as Grounding | undefined;
  const risks = (output.risks ?? []) as string[];
  const opportunities = (output.opportunities ?? []) as string[];

  return (
    <div className="space-y-4">
      {/* ------------------------------------------- Outcome projections */}
      <section className="card-hover rounded-2xl bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <TrendingUp size={16} className="text-emerald-500" />
          <h3 className="font-semibold">Outcome projections</h3>
          <span className="text-xs text-slate-400">
            expected range across three scenarios
          </span>
        </div>

        <ScenarioRangeBand scenarios={scenarios} />

        <div className="mt-5">
          <div className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
            Expected revenue contribution by channel
          </div>
          <PerChannelList perChannel={perChannel} />
        </div>

        {grounding && <GroundingLine grounding={grounding} />}

        <ReasoningBlock label="Analyst's rationale" agent={analyst} />
      </section>

      {/* ------------------------------------------- What could shift it */}
      <section className="card-hover rounded-2xl bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Sparkles size={16} className="text-violet-500" />
          <h3 className="font-semibold">What could shift the outcome</h3>
          <span className="text-xs text-slate-400">
            {risks.length} risk{risks.length === 1 ? '' : 's'} · {opportunities.length}{' '}
            opportunit{opportunities.length === 1 ? 'y' : 'ies'}
          </span>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <RiskColumn risks={risks} />
          <OpportunityColumn opportunities={opportunities} />
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------- data shapes
interface Scenario { roas: number; revenue_usd: number; note: string; }
interface PerChannel {
  channel: string;
  budget_usd: number;
  share: number;
  avg_roas: number;
  expected_revenue_usd: number;
  observations: number;
}
interface Grounding {
  category: string;
  segment: string;
  campaigns: number;
  baseline_roas: number;
  spread: { optimistic_pct: number; pessimistic_pct: number };
}

// ---------------------------------------------------------- scenario range band
function ScenarioRangeBand({ scenarios }: {
  scenarios: { optimistic: Scenario; base: Scenario; pessimistic: Scenario };
}) {
  const pess = scenarios.pessimistic.revenue_usd;
  const opt = scenarios.optimistic.revenue_usd;
  const base = scenarios.base.revenue_usd;
  const range = Math.max(opt - pess, 1);
  const basePos = ((base - pess) / range) * 100;

  return (
    <div>
      {/* Endpoints and midpoint labels above the bar */}
      <div className="mb-1 grid grid-cols-3 gap-2 text-xs">
        <div className="text-left">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-amber-600">
            Pessimistic
          </div>
          <div className="font-bold tabular-nums text-slate-800">
            ${Math.round(pess).toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-500">ROAS {scenarios.pessimistic.roas}</div>
        </div>
        <div className="text-center">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-indigo-600">
            Base
          </div>
          <div className="text-lg font-bold tabular-nums text-slate-900">
            ${Math.round(base).toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-500">ROAS {scenarios.base.roas}</div>
        </div>
        <div className="text-right">
          <div className="text-[10px] font-semibold uppercase tracking-wide text-emerald-600">
            Optimistic
          </div>
          <div className="font-bold tabular-nums text-slate-800">
            ${Math.round(opt).toLocaleString()}
          </div>
          <div className="text-[11px] text-slate-500">ROAS {scenarios.optimistic.roas}</div>
        </div>
      </div>

      {/* The band itself: amber -> indigo -> emerald gradient */}
      <div className="relative mt-2 h-3 w-full rounded-full"
        style={{
          background:
            'linear-gradient(90deg, #fbbf24 0%, #fbbf24 15%, #a5b4fc 45%, #a5b4fc 55%, #34d399 85%, #34d399 100%)',
        }}
      >
        {/* Base marker */}
        <div
          className="absolute top-1/2 h-5 w-1 -translate-x-1/2 -translate-y-1/2 rounded-full bg-indigo-600 shadow"
          style={{ left: `${basePos}%` }}
          title={`Base scenario: $${Math.round(base).toLocaleString()}`}
        />
        {/* Endpoints */}
        <div className="absolute left-0 top-1/2 h-3 w-1 -translate-x-0 -translate-y-1/2 rounded-full bg-amber-500" />
        <div className="absolute right-0 top-1/2 h-3 w-1 translate-x-0 -translate-y-1/2 rounded-full bg-emerald-500" />
      </div>

      {/* Notes strip */}
      <div className="mt-2 grid grid-cols-3 gap-2 text-[10px] leading-tight text-slate-500">
        <div className="text-left italic">{scenarios.pessimistic.note}</div>
        <div className="text-center italic">{scenarios.base.note}</div>
        <div className="text-right italic">{scenarios.optimistic.note}</div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------- per-channel list
function PerChannelList({ perChannel }: { perChannel: PerChannel[] }) {
  if (perChannel.length === 0) {
    return (
      <div className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-400">
        per-channel breakdown unavailable for this run
      </div>
    );
  }
  const maxRev = Math.max(...perChannel.map((p) => p.expected_revenue_usd));
  return (
    <div className="space-y-2">
      {perChannel.map((p) => {
        const width = `${(p.expected_revenue_usd / maxRev) * 100}%`;
        return (
          <div key={p.channel}>
            <div className="mb-0.5 flex items-baseline justify-between text-sm">
              <div className="flex items-center gap-2 font-medium text-slate-800">
                <span
                  className="inline-block h-2 w-2 rounded-full"
                  style={{ backgroundColor: colorFor(p.channel) }}
                />
                {p.channel}
                <span className="text-[10px] font-normal text-slate-400">
                  hist ROAS {p.avg_roas} · {p.observations} obs
                </span>
              </div>
              <div className="tabular-nums text-slate-700">
                <span className="font-semibold">
                  ${Math.round(p.expected_revenue_usd).toLocaleString()}
                </span>
                <span className="mx-1 text-slate-300">·</span>
                <span className="text-xs text-slate-500">
                  on ${Math.round(p.budget_usd).toLocaleString()} spend
                </span>
              </div>
            </div>
            <div className="h-2 w-full overflow-hidden rounded bg-slate-100">
              <div
                className="h-full rounded"
                style={{ width, backgroundColor: colorFor(p.channel) }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------- grounding
function GroundingLine({ grounding }: { grounding: Grounding }) {
  return (
    <div className="mt-4 flex items-start gap-2 rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-600">
      <Info size={12} className="mt-0.5 shrink-0 text-slate-400" />
      <div>
        <span className="font-semibold text-slate-700">How this forecast is built.</span>{' '}
        Anchored on <b>{grounding.campaigns}</b> historical{' '}
        <span className="font-mono text-[11px]">{grounding.category}</span> campaigns
        for segment <b>{grounding.segment}</b>, baseline ROAS{' '}
        <b>{grounding.baseline_roas}</b>. Scenario spread is{' '}
        <b>+{grounding.spread.optimistic_pct}%</b> /{' '}
        <b>{grounding.spread.pessimistic_pct}%</b> around baseline — a heuristic band,
        not a trained forecasting model. Per-channel revenue uses each channel's
        historical average ROAS.
      </div>
    </div>
  );
}

// ---------------------------------------------------------- risks & opps
function RiskColumn({ risks }: { risks: string[] }) {
  return (
    <div className="rounded-xl border border-amber-100 bg-amber-50/50 p-3">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-amber-700">
        <AlertTriangle size={12} /> Risks
      </div>
      {risks.length === 0 ? (
        <p className="text-xs text-slate-500">none identified</p>
      ) : (
        <ul className="space-y-1.5">
          {risks.map((r) => (
            <li key={r} className="flex gap-2 text-sm text-slate-700">
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-400" />
              <span>{r}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OpportunityColumn({ opportunities }: { opportunities: string[] }) {
  return (
    <div className="rounded-xl border border-emerald-100 bg-emerald-50/50 p-3">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-700">
        <Lightbulb size={12} /> Opportunities
      </div>
      {opportunities.length === 0 ? (
        <p className="text-xs text-slate-500">none identified</p>
      ) : (
        <ul className="space-y-1.5">
          {opportunities.map((o) => (
            <li key={o} className="flex gap-2 text-sm text-slate-700">
              <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400" />
              <span>{o}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------- reasoning + chip
function ReasoningBlock({ label, agent }: { label: string; agent: AgentResult }) {
  return (
    <div className="mt-4 rounded-lg border border-slate-100 bg-slate-50/70 p-3">
      <div className="mb-1.5 flex items-center gap-2">
        <Brain size={12} className="text-slate-400" />
        <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
          {label}
        </span>
        <SourceChip source={agent.source} durationS={agent.duration_s} />
      </div>
      <p className="text-sm leading-relaxed text-slate-700">
        <TypeWriter text={agent.reasoning} />
      </p>
    </div>
  );
}

function SourceChip({ source, durationS }: { source: string; durationS: number }) {
  const isModel = source === 'model';
  return (
    <span
      className={`ml-auto inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide ${
        isModel ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
      }`}
      title={
        isModel
          ? `Generated by the LLM in ${durationS}s`
          : `Deterministic fallback used. ${durationS}s`
      }
    >
      {source} · {durationS}s
    </span>
  );
}
