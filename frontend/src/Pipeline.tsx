// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  Compass, Database, Globe, Palette, Puzzle, Rocket, Shield, TrendingUp, Wallet, type LucideIcon,
} from 'lucide-react';
import type { StageEvent } from './api';

const KNOWN: Record<string, { Icon: LucideIcon; name: string; blurb: string }> = {
  data_synthesis: { Icon: Database, name: 'Data Synthesis', blurb: 'topic context data' },
  planner: { Icon: Compass, name: 'Planner', blurb: 'audience & KPIs' },
  media_buyer: { Icon: Wallet, name: 'Media Buyer', blurb: 'budget allocation' },
  analyst: { Icon: TrendingUp, name: 'Analyst', blurb: 'scenarios & risks' },
  creative: { Icon: Palette, name: 'Creative', blurb: 'brand-grounded assets' },
  compliance: { Icon: Shield, name: 'Compliance', blurb: 'claims review' },
  localization: { Icon: Globe, name: 'Localization', blurb: 'transcreation' },
  activation: { Icon: Rocket, name: 'Activation', blurb: 'DSP launch' },
};
const CORE_ORDER = ['planner', 'media_buyer', 'analyst', 'creative'];

export default function Pipeline({ stages, running }: { stages: StageEvent[]; running: boolean }) {
  const state = (key: string) => {
    const evts = stages.filter((s) => s.stage === key);
    if (evts.some((e) => e.status === 'done')) return 'done';
    if (evts.length > 0) return 'active';
    return 'pending';
  };
  const dspSteps = stages.filter((s) => s.stage.startsWith('dsp:'));
  // The pipeline emits an "activation" done event (with the DSP mode) after the
  // last DSP call, however many calls that DSP needed (5 mock, 6 live).
  const activationState = state('activation');
  // Run finished without an activation event: "Launch on the DSP" was off.
  const activationSkipped =
    !running && activationState === 'pending' && stages.some((s) => s.status === 'done');

  // Core agents always render; extra agents (incl. user-created ones) render
  // once they appear in the stage stream, in execution order. Data Synthesis only
  // exists for custom topics and runs before the Planner, so it renders first.
  const extraKeys = [...new Set(
    stages.map((s) => s.stage).filter(
      (k) => !CORE_ORDER.includes(k) && k !== 'activation' && k !== 'data_synthesis' && !k.startsWith('dsp:'),
    ),
  )];
  const synth = stages.some((s) => s.stage === 'data_synthesis') ? ['data_synthesis'] : [];
  const keys = [...synth, ...CORE_ORDER, ...extraKeys, 'activation'];

  return (
    <div className="flex flex-wrap items-stretch gap-2">
      {keys.map((key) => {
        const meta = KNOWN[key] ?? {
          Icon: Puzzle,
          name: key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
          blurb: 'extra agent',
        };
        const st = key === 'activation' ? activationState : state(key);
        const done = stages.find((s) => s.stage === key && s.status === 'done');
        return (
          <div
            key={key}
            className={`min-w-36 flex-1 rounded-xl border px-3 py-2.5 text-sm transition ${
              st === 'done'
                ? 'border-emerald-200 bg-emerald-50'
                : st === 'active'
                  ? 'animate-pulse border-indigo-300 bg-indigo-50'
                  : 'border-slate-200 bg-white opacity-60'
            }`}
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <meta.Icon size={15} className="shrink-0 text-slate-500" /> {meta.name}
              {st === 'done' && key !== 'activation' && (
                <span
                  title={done?.fallback_reason || undefined}
                  className={`ml-1 rounded-full px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                    done?.source === 'model' ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-700'
                  }`}
                >
                  {done?.source ?? ''}
                </span>
              )}
            </div>
            <div className="text-xs text-slate-500">
              {key === 'activation' && activationSkipped
                ? 'not launched (toggle off)'
                : st === 'done' && done?.duration_s != null ? `${done.duration_s}s` : meta.blurb}
              {key === 'activation' && dspSteps.length > 0 && ` (${dspSteps.length} calls)`}
            </div>
          </div>
        );
      })}
      {running && <div className="skeleton min-w-24 flex-1 rounded-xl" />}
    </div>
  );
}
