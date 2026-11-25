// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { Brain, ChevronDown, ChevronRight, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { TypeWriter } from './TypeWriter';
import type { StageEvent } from './api';

const NICE_NAME: Record<string, string> = {
  planner: 'Planner',
  media_buyer: 'Media Buyer',
  analyst: 'Analyst',
  creative: 'Creative',
  data_synthesis: 'Data Synthesis',
  compliance: 'Compliance',
  localization: 'Localization',
  activation: 'Activation',
};

// Rotating "thinking cues" per agent so a pane isn't empty while the model
// is running. These are stock — the real reasoning replaces them on done.
const THINKING_CUES: Record<string, string[]> = {
  planner: [
    'scanning historical campaign data...',
    'ranking segments by average ROAS...',
    'setting KPI targets from category baselines...',
  ],
  media_buyer: [
    'reading channel performance for the top segment...',
    'proposing allocations proportional to historical ROAS...',
    'clamping against constraints (min video, max share)...',
  ],
  analyst: [
    'modeling optimistic / base / pessimistic scenarios...',
    'surfacing risks specific to this plan...',
    'identifying budget-shift opportunities...',
  ],
  creative: [
    'reading brand guidelines and hard rules...',
    'exploring three angles in parallel: aspirational, rational, playful...',
    'composing image prompt honoring palette + negative rules...',
  ],
  data_synthesis: [
    'classifying custom topic against known categories...',
    'proposing category priors with the light model...',
    'expanding synthetic campaign rows...',
  ],
  compliance: [
    'scanning copy for regulated claims...',
    'checking hard rules from the brand guidelines...',
  ],
  localization: [
    'transcreating the top variant for the target market...',
  ],
  activation: [
    'listing the DSP tools...',
    'searching DSP product categories for this brand...',
    'creating the inactive campaign and ad group...',
    'attaching the cropped creative to the ad group...',
  ],
};

/** Renders each agent's thoughts as the pipeline runs: rotating cues while the
 * agent is "started", then a typewriter reveal of the real reasoning when the
 * stage reaches "done". Zero backend plumbing beyond the reasoning field we
 * already emit per stage.
 *
 * Rendered as a collapsible section. `defaultOpen` controls the initial state:
 * open during the run (the streaming reasoning is the wow moment); closed after
 * the run finishes when it lives at the bottom of every tab as reference. */
export function AgentThoughts({
  stages,
  defaultOpen = false,
}: {
  stages: StageEvent[];
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);

  // Pull the latest event per stage name (deduping restart events).
  const latest = new Map<string, StageEvent>();
  for (const s of stages) {
    if (s.stage.startsWith('dsp:')) continue;                // activation has its own view
    const prev = latest.get(s.stage);
    if (!prev || s.ts >= prev.ts) latest.set(s.stage, s);
  }
  // Preserve execution order (planner -> media_buyer -> analyst/creative -> extras).
  const seen = new Set<string>();
  const order: StageEvent[] = [];
  for (const s of stages) {
    if (s.stage.startsWith('dsp:')) continue;
    if (seen.has(s.stage)) continue;
    seen.add(s.stage);
    const evt = latest.get(s.stage);
    if (evt) order.push(evt);
  }

  if (order.length === 0) return null;

  const doneCount = order.filter((s) => s.status === 'done').length;

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
      <button
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-slate-50"
        aria-expanded={open}
      >
        {open ? (
          <ChevronDown size={14} className="text-slate-400" />
        ) : (
          <ChevronRight size={14} className="text-slate-400" />
        )}
        <Brain size={13} className="text-slate-500" />
        <span className="text-xs font-semibold uppercase tracking-wide text-slate-600">
          Agent thoughts
        </span>
        <span className="text-[11px] text-slate-400">
          {doneCount} of {order.length} agent{order.length === 1 ? '' : 's'} · click to{' '}
          {open ? 'hide' : 'view'} reasoning
        </span>
      </button>
      {open && (
        <div className="grid gap-2 border-t border-slate-100 p-3 md:grid-cols-2">
          {order.map((s) => (
            <ThoughtCard key={s.stage} stage={s} />
          ))}
        </div>
      )}
    </div>
  );
}

function ThoughtCard({ stage }: { stage: StageEvent }) {
  const running = stage.status !== 'done';
  const label = NICE_NAME[stage.stage] ?? stage.stage.replace(/_/g, ' ');
  const cues = THINKING_CUES[stage.stage] ?? ['thinking...'];

  return (
    <div
      className={`rounded-xl border p-3 text-sm shadow-sm transition ${
        running ? 'border-indigo-200 bg-indigo-50/40' : 'border-slate-200 bg-white'
      }`}
    >
      <div className="mb-1 flex items-center gap-1.5">
        <span className="text-xs font-semibold text-slate-700">{label}</span>
        {running ? (
          <span className="ml-1 flex items-center gap-1 text-[10px] text-indigo-600">
            <Loader2 size={10} className="animate-spin" /> thinking
          </span>
        ) : (
          <span
            title={stage.fallback_reason || undefined}
            className={`ml-1 rounded-full px-1.5 py-0.5 text-[10px] font-bold uppercase ${
              stage.source === 'model' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
            }`}
          >
            {stage.source}
          </span>
        )}
      </div>
      {running ? (
        <RotatingCues cues={cues} />
      ) : (
        <TypeWriter text={stage.reasoning ?? '(no reasoning returned)'} className="text-slate-700" />
      )}
      {!running && stage.source === 'fallback' && stage.fallback_reason && (
        <p className="mt-1 text-[11px] text-amber-700">why fallback: {stage.fallback_reason}</p>
      )}
    </div>
  );
}

/** Cycle through short thinking cues while the agent is running. Pure CSS
 * animation would be nicer but hooks are cheaper to reason about. */
function RotatingCues({ cues }: { cues: string[] }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setI((n) => (n + 1) % cues.length), 1500);
    return () => window.clearInterval(t);
  }, [cues]);
  return <span className="italic text-slate-500">{cues[i]}</span>;
}
