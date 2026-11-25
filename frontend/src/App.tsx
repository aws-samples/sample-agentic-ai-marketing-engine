// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { LayoutDashboard, Megaphone, RefreshCw } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { AgentThoughts } from './AgentThoughts';
import { api, type RunRequest, type RunState } from './api';
import ConfigPanel from './ConfigPanel';
import Optimizer from './Optimizer';
import Pipeline from './Pipeline';
import Results from './Results';

export default function App() {
  const [runId, setRunId] = useState<string | null>(null);
  const [run, setRun] = useState<RunState | null>(null);
  const [view, setView] = useState<'results' | 'optimizer'>('results');
  const poll = useRef<number | null>(null);

  const startRun = async (req: RunRequest) => {
    setView('results');
    const { run_id } = await api.startRun(req);
    setRunId(run_id);
    setRun({ status: 'running', stages: [], has_image: false });
  };

  useEffect(() => {
    if (!runId || run?.status !== 'running') return;
    let misses = 0;
    poll.current = window.setInterval(async () => {
      try {
        const s = await api.runStatus(runId);
        misses = 0;
        setRun(s);
        if (s.status !== 'running' && poll.current) window.clearInterval(poll.current);
      } catch (err) {
        // Runs live in the API process's memory. If the backend restarts mid-run
        // (uvicorn --reload after a code edit, or a manual restart) the run is
        // gone for good: stop polling and say so instead of spinning forever.
        if (++misses < 12) return;   // ~10 s: a reload restart takes a few seconds
        if (poll.current) window.clearInterval(poll.current);
        setRun({
          status: 'error', stages: [], has_image: false,
          error: `lost contact with the engine (${String(err)}). It probably restarted after a code change - run the engine again.`,
        });
      }
    }, 800);
    return () => { if (poll.current) window.clearInterval(poll.current); };
  }, [runId, run?.status]);

  return (
    <div className="flex h-screen flex-col">
      {/* hero-pattern sets background-image, so the dark base must be background-color */}
      <header className="hero-pattern bg-slate-900 px-6 py-4 text-white">
        <div className="flex items-center justify-between">
          <div>
            <h1 className="flex items-center gap-2 text-lg font-bold">
              <Megaphone size={20} className="text-amber-400" /> Agentic AI Marketing Engine
            </h1>
            <p className="text-xs text-slate-300">
              Planner &rarr; Media Buyer &rarr; (Analyst &#8741; Creative) &rarr; Activation &rarr; Optimizer &middot; Amazon Bedrock + Strands Agents
            </p>
          </div>
          {run?.status === 'done' && (
            <div className="flex gap-1 rounded-xl bg-white/10 p-1">
              <button onClick={() => setView('results')}
                className={`flex items-center gap-1.5 rounded-lg px-4 py-1.5 text-sm font-medium ${view === 'results' ? 'bg-white text-slate-900' : 'text-white'}`}>
                <LayoutDashboard size={15} /> Campaign
              </button>
              <button onClick={() => setView('optimizer')}
                className={`flex items-center gap-1.5 rounded-lg px-4 py-1.5 text-sm font-medium ${view === 'optimizer' ? 'bg-white text-slate-900' : 'text-white'}`}>
                <RefreshCw size={15} /> Optimizer (Track C)
              </button>
            </div>
          )}
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <ConfigPanel running={run?.status === 'running'} onRun={startRun} />
        <main className="flex-1 space-y-4 overflow-y-auto p-6">
          {!run && (
            <div className="mt-24 text-center text-slate-400">
              <Megaphone size={48} className="mx-auto text-slate-300" />
              <p className="mt-4 font-medium">Configure your campaign on the left and run the engine.</p>
              <p className="text-sm">Every agent shows its reasoning. Every budget move waits for you.</p>
            </div>
          )}
          {run && <Pipeline stages={run.stages} running={run.status === 'running'} />}
          {/* Streaming reasoning: opens automatically while the pipeline runs so
              users see the "wow" moment of watching each agent think. */}
          {run?.status === 'running' && (
            <AgentThoughts stages={run.stages} defaultOpen={true} />
          )}
          {run?.status === 'error' && (
            <div className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">pipeline error: {run.error}</div>
          )}
          {run?.status === 'done' && runId && view === 'results' && <Results run={run} runId={runId} />}
          {run?.status === 'done' && runId && view === 'optimizer' && <Optimizer runId={runId} />}
        </main>
      </div>
    </div>
  );
}
