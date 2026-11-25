// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { Bot, Check, Play, X } from 'lucide-react';
import { useState } from 'react';
import { api } from './api';
import type { DecisionReasonCode } from './api';
import { WhatIf } from './WhatIf';

interface Perf {
  channel: string; forecast_usd: number; actual_usd: number; delta_pct: number; roas: number; fatigued: boolean;
}

const DECISION_REASONS: { value: DecisionReasonCode; label: string }[] = [
  { value: 'performance_below_forecast', label: 'Performance is sufficiently below forecast' },
  { value: 'destination_outperforming', label: 'The destination channel is performing better' },
  { value: 'budget_shift_too_large', label: 'The proposed budget shift is too large' },
  { value: 'insufficient_evidence', label: 'There is not enough evidence yet' },
  { value: 'risk_of_waiting', label: 'The risk of waiting is greater than the risk of changing' },
];

const decisionReasonLabel = (code?: DecisionReasonCode) =>
  DECISION_REASONS.find((reason) => reason.value === code)?.label;

export default function Optimizer({ runId }: { runId: string }) {
  const [shift, setShift] = useState(0.2);
  const [pause, setPause] = useState(0.5);
  const [maxP, setMaxP] = useState(1);
  const [focus, setFocus] = useState('balanced');
  const [sid, setSid] = useState<string | null>(null);
  const [state, setState] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [decisionReason, setDecisionReason] = useState<DecisionReasonCode | ''>('');

  const start = async () => {
    setBusy(true);
    setDecisionReason('');
    try {
      const { session_id } = await api.optimizerStart({
        run_id: runId, budget_shift_trigger: shift, pause_channel_trigger: pause,
        max_proposals_per_week: maxP, optimization_focus: focus,
      });
      setSid(session_id);
      setState(await api.optimizerState(session_id));
    } finally {
      setBusy(false);
    }
  };

  const decide = async (decision: 'approve' | 'reject') => {
    if (!sid || (state?.proposal && !decisionReason)) return;
    setBusy(true);
    try {
      setState(await api.optimizerDecision(sid, decision, decisionReason || undefined));
      setDecisionReason('');
    } finally {
      setBusy(false);
    }
  };

  const input = 'rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-sm';
  const decisionInput = 'w-full rounded-lg border border-amber-200 bg-white px-3 py-2 text-sm text-slate-700 focus:border-indigo-400 focus:outline-none';

  return (
    <div className="space-y-4">
      <div className="card-hover accent-indigo rounded-xl bg-white p-4 shadow-sm">
        <h3 className="mb-3 font-semibold">Optimizer guardrails: your agent's autonomy dial</h3>
        <div className="grid gap-4 md:grid-cols-4">
          <div><span className="text-xs text-slate-500">Budget-shift trigger: {(shift * 100).toFixed(0)}%</span>
            <input type="range" min={0.05} max={0.5} step={0.05} value={shift}
              onChange={(e) => setShift(+e.target.value)} className="w-full accent-indigo-500" /></div>
          <div><span className="text-xs text-slate-500">Pause trigger: {(pause * 100).toFixed(0)}%</span>
            <input type="range" min={0.3} max={0.9} step={0.05} value={pause}
              onChange={(e) => setPause(+e.target.value)} className="w-full accent-indigo-500" /></div>
          <div><span className="text-xs text-slate-500">Max proposals/week</span><br />
            <select className={input} value={maxP} onChange={(e) => setMaxP(+e.target.value)}>
              {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
            </select></div>
          <div><span className="text-xs text-slate-500">Focus</span><br />
            <select className={input} value={focus} onChange={(e) => setFocus(e.target.value)}>
              {['balanced', 'roas', 'conversions', 'cpa'].map((f) => <option key={f}>{f}</option>)}
            </select></div>
        </div>
        <button onClick={start} disabled={busy}
          className="mt-4 flex items-center gap-2 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40">
          <Play size={15} /> {sid ? 'Restart simulation' : 'Start simulation'}
        </button>
      </div>

      {/* What-if simulator lives above the weekly HITL loop. Once the session
          starts, users can drag sliders BEFORE approving any proposal to
          see the deterministic forecast for their hypothetical allocation. */}
      {sid && state && state.current_allocations && (
        <WhatIf
          sid={sid}
          baseline={state.current_allocations}
          weeks={state.weeks ?? 4}
          baselineRoas={state.baseline_roas ?? 1}
        />
      )}

      {state?.log?.length > 0 && (
        <div className="space-y-1.5">
          {state.log.map((l: any, i: number) => {
            const reason = decisionReasonLabel(l.reason_code);
            return (
              <div key={i} className={`rounded-lg px-3 py-2 text-sm ${l.decision === 'approved' ? 'bg-emerald-50 text-emerald-800' : l.decision === 'rejected' ? 'bg-rose-50 text-rose-800' : 'bg-slate-100 text-slate-500'}`}>
                <div>
                  week {l.week}: {l.decision === 'no_proposal' ? 'no guardrail triggered' :
                    `${l.decision}: ${l.proposal.type === 'pause_channel' ? `pause ${l.proposal.channel}` :
                      `shift $${l.proposal.amount_usd.toLocaleString()} ${l.proposal.from_channel} → ${l.proposal.to_channel}`}`}
                </div>
                {reason && <div className="mt-0.5 text-xs opacity-75">Reason: {reason}</div>}
              </div>
            );
          })}
        </div>
      )}

      {state && !state.finished && (
        <div className="card-hover rounded-xl bg-white p-4 shadow-sm">
          <h3 className="mb-3 font-semibold">Week {state.week}: actual vs forecast</h3>
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase text-slate-400">
              <th className="pb-2">Channel</th><th>Forecast</th><th>Actual</th><th>Δ%</th><th>ROAS</th></tr></thead>
            <tbody>
              {state.performance.map((p: Perf) => (
                <tr key={p.channel} className="border-t border-slate-100">
                  <td className="py-2 font-medium">{p.channel}</td>
                  <td>${p.forecast_usd.toLocaleString()}</td>
                  <td>${p.actual_usd.toLocaleString()}</td>
                  <td className={p.delta_pct < -20 ? 'font-bold text-rose-600' : p.delta_pct < 0 ? 'text-amber-600' : 'text-emerald-600'}>
                    {p.delta_pct > 0 ? '+' : ''}{p.delta_pct}%
                  </td>
                  <td>{p.roas}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {state.proposal ? (
            <div className="accent-amber mt-4 rounded-xl bg-amber-50 p-4">
              <div className="flex items-center gap-1.5 font-semibold">
                <Bot size={16} /> Proposal: {state.proposal.type === 'pause_channel'
                  ? <>pause <b>{state.proposal.channel}</b></>
                  : <>shift <b>${state.proposal.amount_usd.toLocaleString()}</b> {state.proposal.from_channel} &rarr; {state.proposal.to_channel}</>}
              </div>
              <div className="text-xs text-slate-500">{state.proposal.trigger}</div>
              <p className="mt-2 whitespace-pre-wrap text-sm text-slate-700">{state.proposal.reasoning}</p>
              <label htmlFor="optimizer-decision-reason"
                className="mb-1 mt-3 block text-xs font-semibold uppercase tracking-wide text-slate-500">
                Why are you making this decision?
              </label>
              <select
                id="optimizer-decision-reason"
                aria-label="Decision reason"
                className={decisionInput}
                value={decisionReason}
                onChange={(e) => setDecisionReason(e.target.value as DecisionReasonCode | '')}
              >
                <option value="">Choose a reason</option>
                {DECISION_REASONS.map((reason) => (
                  <option key={reason.value} value={reason.value}>{reason.label}</option>
                ))}
              </select>
              <div className="mt-3 flex gap-2">
                <button onClick={() => decide('approve')} disabled={busy || !decisionReason}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-500 py-2 font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">
                  <Check size={16} /> Approve</button>
                <button onClick={() => decide('reject')} disabled={busy || !decisionReason}
                  className="flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-rose-500 py-2 font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40">
                  <X size={16} /> Reject</button>
              </div>
              <p className="mt-2 text-center text-xs text-slate-400">only your approval moves budget; that's the design</p>
            </div>
          ) : (
            <button onClick={() => decide('approve')} disabled={busy}
              className="mt-4 w-full rounded-lg border border-slate-200 py-2 text-sm text-slate-600 disabled:opacity-40">
              No guardrail triggered, advance to next week
            </button>
          )}
        </div>
      )}

      {state?.finished && (
        <div className="card-hover accent-emerald rounded-xl bg-white p-4 text-center shadow-sm">
          <p className="font-semibold">Simulation complete.</p>
          <p className="text-sm text-slate-500">Change the triggers and restart: aggressive (10%) vs conservative (30%+) produce very different agents.</p>
        </div>
      )}
    </div>
  );
}
