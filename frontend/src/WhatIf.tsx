// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { RotateCcw, Sparkles, TrendingUp } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api, type SimResult } from './api';

interface Allocation {
  channel: string;
  budget_usd: number;
  share?: number;
}

/** What-if: drag budget sliders per channel, watch the forecast re-project
 * in real time. Backed by the deterministic simulator, zero AI calls. */
export function WhatIf({
  sid,
  baseline,
  weeks,
  baselineRoas,
}: {
  sid: string;
  baseline: Allocation[];
  weeks: number;
  baselineRoas: number;
}) {
  // Snapshot the baseline totals so slider ranges are stable across drags.
  const totalBudget = useMemo(
    () => baseline.reduce((s, a) => s + a.budget_usd, 0),
    [baseline]
  );

  // Local editable allocation state. Reseeds when the baseline (session) changes.
  const [alloc, setAlloc] = useState<Allocation[]>(() => baseline.map((a) => ({ ...a })));
  const [sim, setSim] = useState<SimResult | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    setAlloc(baseline.map((a) => ({ ...a })));
  }, [baseline]);

  const currentTotal = alloc.reduce((s, a) => s + a.budget_usd, 0);

  // Debounced call to the simulator endpoint (250ms after the last change).
  const simulate = useCallback(
    (next: Allocation[]) => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
      debounceRef.current = window.setTimeout(async () => {
        setBusy(true);
        try {
          const r = await api.optimizerSimulate(
            sid,
            next.map(({ channel, budget_usd }) => ({ channel, budget_usd }))
          );
          setSim(r);
          setSimError(null);
        } catch (e: any) {
          // Keep the last good projection on screen, but say that this one failed
          // (a silent miss here looks like the sliders stopped working).
          setSimError(String(e?.message ?? e));
        } finally {
          setBusy(false);
        }
      }, 250);
    },
    [sid]
  );

  // Fire once on mount so the baseline projection is populated.
  useEffect(() => {
    simulate(alloc);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid]);

  const setChannelBudget = (channel: string, budget: number) => {
    const next = alloc.map((a) =>
      a.channel === channel ? { ...a, budget_usd: Math.max(0, budget) } : a
    );
    setAlloc(next);
    simulate(next);
  };

  const reset = () => {
    const next = baseline.map((a) => ({ ...a }));
    setAlloc(next);
    simulate(next);
  };

  const isDirty = alloc.some(
    (a, i) => Math.round(a.budget_usd) !== Math.round(baseline[i]?.budget_usd ?? 0)
  );

  // Baseline projection: full baseline budget * baseline ROAS (rough anchor).
  const baselineRevenue = totalBudget * baselineRoas;
  const projected = sim?.projected_revenue_usd ?? baselineRevenue;
  const deltaVsBaselineRevenue = projected - baselineRevenue;
  const deltaPct = baselineRevenue > 0 ? (deltaVsBaselineRevenue / baselineRevenue) * 100 : 0;

  return (
    <div className="card-hover accent-violet rounded-xl bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center gap-2">
        <Sparkles size={16} className="text-violet-500" />
        <h3 className="font-semibold">What if you moved the budget?</h3>
        <span className="text-xs text-slate-500">
          drag any slider; the forecast updates instantly (deterministic simulator, no AI)
        </span>
        {isDirty && (
          <button
            onClick={reset}
            className="ml-auto flex items-center gap-1 rounded-lg bg-slate-100 px-2 py-1 text-xs text-slate-600 hover:bg-slate-200"
          >
            <RotateCcw size={11} /> reset
          </button>
        )}
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-3">
          {alloc.map((a) => {
            const base = baseline.find((b) => b.channel === a.channel)?.budget_usd ?? 0;
            const max = Math.max(totalBudget, base * 1.5) || 10000;
            return (
              <div key={a.channel}>
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium">{a.channel}</span>
                  <span className="tabular-nums text-slate-600">
                    ${Math.round(a.budget_usd).toLocaleString()}
                    <span className="ml-1.5 text-xs text-slate-400">
                      (baseline ${Math.round(base).toLocaleString()})
                    </span>
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={max}
                  step={Math.max(500, Math.floor(max / 200))}
                  value={a.budget_usd}
                  onChange={(e) => setChannelBudget(a.channel, +e.target.value)}
                  className="w-full accent-violet-500"
                />
              </div>
            );
          })}
          <div className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-600">
            proposed total:{' '}
            <span className="font-semibold tabular-nums">
              ${Math.round(currentTotal).toLocaleString()}
            </span>{' '}
            · baseline{' '}
            <span className="tabular-nums">
              ${Math.round(totalBudget).toLocaleString()}
            </span>{' '}
            · {weeks} weeks
          </div>
        </div>

        <div className="space-y-3">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase text-slate-500">
              <TrendingUp size={12} /> Projected revenue
              {busy && <span className="ml-1 text-[10px] text-violet-500">simulating...</span>}
            </div>
            <div className="mt-1 text-2xl font-bold tabular-nums">
              ${Math.round(projected).toLocaleString()}
            </div>
            <div
              className={`text-xs font-medium ${
                deltaPct >= 0 ? 'text-emerald-600' : 'text-rose-600'
              }`}
            >
              {deltaPct >= 0 ? '+' : ''}
              {deltaPct.toFixed(1)}% vs baseline revenue
            </div>
            {sim && (
              <div className="mt-1 text-xs text-slate-500">
                projected ROAS{' '}
                <span className="font-semibold text-slate-700">{sim.projected_roas}</span>
              </div>
            )}
            {simError && (
              <div className="mt-2 rounded-md bg-rose-50 px-2 py-1 text-xs text-rose-700">
                The simulator could not project this allocation ({simError}). The figures
                shown are from the last projection that worked.
              </div>
            )}
          </div>

          {sim && (
            <div className="rounded-lg border border-slate-200 bg-white p-3">
              <div className="mb-1.5 text-xs font-semibold uppercase text-slate-500">
                per-channel projection
              </div>
              <table className="w-full text-xs">
                <thead className="text-slate-400">
                  <tr>
                    <th className="pb-1 text-left font-medium">Channel</th>
                    <th className="pb-1 text-right font-medium">Budget</th>
                    <th className="pb-1 text-right font-medium">Revenue</th>
                    <th className="pb-1 text-right font-medium">ROAS</th>
                  </tr>
                </thead>
                <tbody>
                  {sim.by_channel.map((c) => (
                    <tr key={c.channel} className="border-t border-slate-100">
                      <td className="py-1 font-medium">{c.channel}</td>
                      <td className="py-1 text-right tabular-nums">
                        ${Math.round(c.budget_usd).toLocaleString()}
                      </td>
                      <td className="py-1 text-right tabular-nums">
                        ${Math.round(c.total_revenue_usd).toLocaleString()}
                      </td>
                      <td className="py-1 text-right tabular-nums">{c.avg_roas}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
