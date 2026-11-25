// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { Brain, Check, Target, Users, Wallet } from 'lucide-react';
import { colorFor } from './channelColors';
import { TypeWriter } from './TypeWriter';
import type { AgentResult } from './api';

/** Plan tab: media mix + audience, laid out as two full-width cards.
 *
 * Design rules (agreed with the user before build):
 *  - No overlap with the sidebar (which shows the INPUTS: budget, channels, constraints)
 *  - No overlap with the Forecast tab (which shows projected outcomes: ROAS scenarios,
 *    revenue, risks). Plan is strictly the media plan artifacts.
 *  - Marketing surface first; builder detail as small chips + tooltips.
 */
export function PlanTab({
  media_buyer,
  planner,
  brief,
}: {
  media_buyer: AgentResult;
  planner: AgentResult;
  brief: any;
}) {
  const allocations = media_buyer.output.allocations as Allocation[];
  const segments = planner.output.segments as Segment[];

  return (
    <div className="space-y-4">
      {/* -------------------------------------------- Media mix section */}
      <section className="card-hover rounded-2xl bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Wallet size={16} className="text-indigo-500" />
          <h3 className="font-semibold">Media mix</h3>
          <span className="text-xs text-slate-400">
            how the Media Buyer split ${brief.total_budget_usd.toLocaleString()} across {allocations.length} channels
          </span>
        </div>

        <div className="grid gap-6 md:grid-cols-[220px_1fr]">
          <MediaMixDonut allocations={allocations} />
          <MediaMixBars allocations={allocations} durationWeeks={brief.duration_weeks} />
        </div>

        <Guardrails brief={brief} allocations={allocations} />

        <ReasoningBlock label="Media Buyer's rationale" agent={media_buyer} />
      </section>

      {/* -------------------------------------------- Audience section */}
      <section className="card-hover rounded-2xl bg-white p-5 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <Users size={16} className="text-violet-500" />
          <h3 className="font-semibold">Audience</h3>
          <span className="text-xs text-slate-400">
            {segments.length} segment{segments.length === 1 ? '' : 's'} ranked by historical performance
          </span>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          <SegmentHero segment={segments[0]} rank={1} />
          {segments.slice(1, 3).map((s, i) => (
            <SegmentThumbnail key={s.age_group} segment={s} rank={i + 2} />
          ))}
        </div>

        <KpiTargets targets={planner.output.kpi_targets as KpiTargetValues | undefined} />

        <ReasoningBlock label="Planner's rationale" agent={planner} />
      </section>
    </div>
  );
}

// ---------------------------------------------------------- data shapes
interface Allocation {
  channel: string;
  share: number;
  budget_usd: number;
  rationale: string;
  retargeting_line_item?: boolean;
}
interface Segment {
  age_group: string;
  rationale: string;
  expected_roas: number;
}
interface KpiTargetValues {
  roas?: number;
  ctr?: number;         // fraction, e.g. 0.0231
  conversions?: number;
}

// ---------------------------------------------------------- KPI targets
/** The Planner's targets: the Analyst forecasts against the ROAS, and a budget or
 * channel change in the sidebar moves them (Track A, experiment 3). */
function KpiTargets({ targets }: { targets?: KpiTargetValues }) {
  if (!targets) return null;
  const cells = [
    { label: 'Target ROAS', value: targets.roas != null ? `${Number(targets.roas).toFixed(2)}x` : '—' },
    { label: 'Target CTR', value: targets.ctr != null ? `${(Number(targets.ctr) * 100).toFixed(2)}%` : '—' },
    { label: 'Conversions', value: targets.conversions != null ? Number(targets.conversions).toLocaleString() : '—' },
  ];
  return (
    <div className="mt-4 rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
      <div className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
        Planner's KPI targets
        <span className="ml-2 font-normal normal-case tracking-normal text-slate-400">
          set from the top segment's history; the Analyst forecasts against the ROAS
        </span>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {cells.map((c) => (
          <div key={c.label} className="rounded-md bg-white px-3 py-1.5">
            <div className="text-[10px] uppercase tracking-wide text-slate-400">{c.label}</div>
            <div className="text-base font-semibold tabular-nums text-slate-800">{c.value}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------- donut chart
function MediaMixDonut({ allocations }: { allocations: Allocation[] }) {
  // Standard stroke-dasharray donut. Each slice is a full circle whose stroke
  // covers only its share of the circumference; consecutive slices offset by
  // the sum of previous shares. Rotated -90deg so 12 o'clock is 0.
  const R = 40;
  const CIRC = 2 * Math.PI * R;
  let cumulative = 0;

  return (
    <div className="flex flex-col items-center">
      <svg viewBox="0 0 100 100" className="h-44 w-44 -rotate-90">
        <circle cx="50" cy="50" r={R} stroke="#e2e8f0" strokeWidth="14" fill="none" />
        {allocations.map((a) => {
          const dashLen = a.share * CIRC;
          const el = (
            <circle
              key={a.channel}
              cx="50" cy="50" r={R}
              stroke={colorFor(a.channel)}
              strokeWidth="14"
              fill="none"
              strokeDasharray={`${dashLen} ${CIRC - dashLen}`}
              strokeDashoffset={-cumulative * CIRC}
            >
              <title>{a.channel}: {(a.share * 100).toFixed(0)}% · ${a.budget_usd.toLocaleString()}</title>
            </circle>
          );
          cumulative += a.share;
          return el;
        })}
      </svg>
      {/* Compact legend below the donut */}
      <div className="mt-2 flex flex-wrap justify-center gap-x-3 gap-y-1">
        {allocations.map((a) => (
          <span key={a.channel} className="inline-flex items-center gap-1 text-[11px] text-slate-600">
            <span
              className="inline-block h-2 w-2 rounded-full"
              style={{ backgroundColor: colorFor(a.channel) }}
            />
            {a.channel}
          </span>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------- bar list
function MediaMixBars({
  allocations,
  durationWeeks,
}: {
  allocations: Allocation[];
  durationWeeks: number;
}) {
  const maxBudget = Math.max(...allocations.map((a) => a.budget_usd));

  return (
    <div className="space-y-2.5">
      {allocations.map((a) => {
        const weekly = a.budget_usd / Math.max(durationWeeks, 1);
        const width = `${(a.budget_usd / maxBudget) * 100}%`;
        return (
          <div key={a.channel}>
            <div className="mb-0.5 flex items-baseline justify-between text-sm">
              <div className="flex items-center gap-2 font-medium text-slate-800">
                <span
                  className="inline-block h-2 w-2 rounded-full"
                  style={{ backgroundColor: colorFor(a.channel) }}
                />
                {a.channel}
                {a.retargeting_line_item && (
                  <span
                    className="ml-1 rounded-full bg-emerald-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-emerald-700"
                    title="Retargeting line item required by the constraints panel"
                  >
                    retargeting
                  </span>
                )}
              </div>
              <div className="tabular-nums text-slate-600">
                <span className="font-semibold">{(a.share * 100).toFixed(0)}%</span>
                <span className="mx-1 text-slate-300">·</span>
                <span>${a.budget_usd.toLocaleString()}</span>
              </div>
            </div>
            <div className="h-2 w-full overflow-hidden rounded bg-slate-100">
              <div
                className="h-full rounded"
                style={{ width, backgroundColor: colorFor(a.channel) }}
              />
            </div>
            <div className="mt-0.5 flex justify-between text-[10px] text-slate-400">
              <span title={a.rationale}>{truncate(a.rationale, 60)}</span>
              <span>${Math.round(weekly).toLocaleString()}/wk</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------- guardrails checklist
function Guardrails({
  brief,
  allocations,
}: {
  brief: any;
  allocations: Allocation[];
}) {
  const c = brief.constraints;
  const top = allocations.reduce(
    (best, a) => (a.share > best.share ? a : best),
    allocations[0]
  );
  const video = allocations.find((a) => a.channel === 'Video');
  const retargeting = allocations.find((a) => a.retargeting_line_item);

  const rules: { ok: boolean; label: string; detail: string; enabled: boolean }[] = [
    {
      enabled: true,
      ok: top.share <= c.max_channel_share + 1e-6,
      label: `Max channel share ≤ ${(c.max_channel_share * 100).toFixed(0)}%`,
      detail: `highest is ${top.channel} at ${(top.share * 100).toFixed(0)}%`,
    },
    {
      enabled: !!c.min_video_share && !!video,
      ok: !video || video.share >= c.min_video_share - 1e-6,
      label: `Min Video share ≥ ${(c.min_video_share * 100).toFixed(0)}%`,
      detail: video ? `Video at ${(video.share * 100).toFixed(0)}%` : 'no Video channel selected',
    },
    {
      enabled: !!c.require_retargeting,
      ok: !!retargeting,
      label: 'Retargeting line item required',
      detail: retargeting
        ? `active on ${retargeting.channel}`
        : 'not applied — no eligible channel',
    },
  ].filter((r) => r.enabled);

  if (rules.length === 0) return null;

  return (
    <div className="mt-4 rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
        Guardrails enforced by <span className="font-mono">MediaBuyerAgent.validate()</span>
      </div>
      <ul className="space-y-1">
        {rules.map((r) => (
          <li key={r.label} className="flex items-center gap-2 text-xs">
            {r.ok ? (
              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-emerald-700">
                <Check size={10} strokeWidth={3} />
              </span>
            ) : (
              <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-amber-100 text-[9px] font-bold text-amber-700">
                !
              </span>
            )}
            <span className="font-medium text-slate-700">{r.label}</span>
            <span className="text-slate-400">— {r.detail}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------- segments
function SegmentHero({ segment, rank }: { segment: Segment; rank: number }) {
  return (
    <div className="rounded-xl border-2 border-violet-200 bg-gradient-to-br from-violet-50 to-white p-4 md:col-span-1">
      <div className="mb-1 flex items-center gap-2">
        <Target size={14} className="text-violet-500" />
        <span className="text-[10px] font-semibold uppercase tracking-wide text-violet-600">
          Primary segment · #{rank}
        </span>
      </div>
      <div className="text-2xl font-bold text-slate-900">{segment.age_group}</div>
      <div className="mt-1 text-sm text-slate-600">
        Expected ROAS <span className="font-semibold text-violet-700">{segment.expected_roas}</span>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-slate-600">{segment.rationale}</p>
    </div>
  );
}

function SegmentThumbnail({ segment, rank }: { segment: Segment; rank: number }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-1 flex items-center gap-2">
        <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
          Segment · #{rank}
        </span>
      </div>
      <div className="text-lg font-semibold text-slate-800">{segment.age_group}</div>
      <div className="mt-1 text-xs text-slate-600">
        Expected ROAS <span className="font-semibold text-slate-700">{segment.expected_roas}</span>
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
        {truncate(segment.rationale, 100)}
      </p>
    </div>
  );
}

// ---------------------------------------------------------- reasoning block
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

// ---------------------------------------------------------- source chip
/** Small model/fallback provenance chip — the builder-layer transparency. */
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
          : `Deterministic fallback used — Bedrock unavailable or offline mode. ${durationS}s`
      }
    >
      {source} · {durationS}s
    </span>
  );
}

// ---------------------------------------------------------- helpers
function truncate(s: string, n: number): string {
  return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s;
}
