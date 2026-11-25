// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  Backpack, Droplets, Flag, Gamepad2, ImageIcon, Palette, PenLine, Puzzle, Rocket,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, type ExtraAgent, type RunRequest } from './api';

const PRESETS = [
  { slug: 'lumina-skincare', Icon: Droplets, name: 'Lumina Skincare', blurb: 'Gen Z awareness' },
  { slug: 'trailpeak', Icon: Backpack, name: 'TrailPeak', blurb: 'Outdoor apparel launch' },
  { slug: 'voltedge', Icon: Gamepad2, name: 'VoltEdge', blurb: 'Gaming headset, Q4' },
  { slug: 'city-lights-marathon', Icon: Flag, name: 'City Lights Marathon', blurb: 'Multi-geo event' },
  { slug: 'custom', Icon: PenLine, name: 'Custom', blurb: 'Describe your own' },
];
const CHANNELS = ['Display', 'Video', 'Search', 'Social', 'Audio', 'CTV'];
const OBJECTIVES = ['brand_awareness', 'product_launch', 'conversions', 'retargeting', 'event_promotion', 'loyalty'];

const label = 'block text-xs font-semibold uppercase tracking-wide text-slate-500 mb-1';
const input = 'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm focus:border-indigo-400 focus:outline-none';

export default function ConfigPanel({ running, onRun }: { running: boolean; onRun: (req: RunRequest) => void }) {
  const [preset, setPreset] = useState('lumina-skincare');
  const [brandName, setBrandName] = useState('Acme Widgets');
  const [description, setDescription] = useState('Smart home widget launch for busy families');
  const [category, setCategory] = useState('smart home devices');
  const [objective, setObjective] = useState('brand_awareness');
  const [budget, setBudget] = useState(100000);
  const [weeks, setWeeks] = useState(8);
  const [channels, setChannels] = useState(['Social', 'Video', 'Search', 'Display']);
  const [maxShare, setMaxShare] = useState(0.4);
  const [minVideo, setMinVideo] = useState(0.2);
  const [retargeting, setRetargeting] = useState(true);
  const [style, setStyle] = useState('minimalist');
  const [tone, setTone] = useState('conversational');
  const [direction, setDirection] = useState('');
  const [genImage, setGenImage] = useState(true);
  const [activate, setActivate] = useState(true);
  const [catalog, setCatalog] = useState<ExtraAgent[]>([]);
  const [enabled, setEnabled] = useState<Record<string, boolean>>({});
  const [optionFor, setOptionFor] = useState<Record<string, string>>({});

  useEffect(() => {
    api.extras().then((agents) => {
      setCatalog(agents);
      setOptionFor((cur) => {
        const next = { ...cur };
        for (const a of agents) if (a.options?.length && !next[a.id]) next[a.id] = a.options[0];
        return next;
      });
    }).catch(() => {});
  }, []);

  const toggleChannel = (ch: string) =>
    setChannels((cur) => (cur.includes(ch) ? cur.filter((c) => c !== ch) : [...cur, ch]));
  const channelsOk = channels.length >= 2 && channels.length <= 5;
  const customOk = preset !== 'custom' || (brandName.trim() && description.trim() && category.trim());

  const extras = catalog
    .filter((a) => enabled[a.id])
    .map((a) => (a.options?.length ? `${a.id}:${optionFor[a.id]}` : a.id));

  return (
    <aside className="w-80 shrink-0 space-y-5 overflow-y-auto border-r border-slate-200 bg-white p-5">
      <div>
        <span className={label}>Campaign</span>
        <div className="space-y-1.5">
          {PRESETS.map(({ slug, Icon, name, blurb }) => (
            <button
              key={slug}
              onClick={() => setPreset(slug)}
              className={`card-hover flex w-full items-center gap-2.5 rounded-lg border px-3 py-2 text-left text-sm ${
                preset === slug ? 'border-indigo-400 bg-indigo-50' : 'border-slate-200 bg-white'
              }`}
            >
              <Icon size={16} className="shrink-0 text-indigo-500" />
              <span>
                <span className="font-medium">{name}</span>
                <span className="ml-1 text-xs text-slate-400">{blurb}</span>
              </span>
            </button>
          ))}
        </div>
      </div>

      {preset === 'custom' && (
        <div className="space-y-3 rounded-lg bg-slate-50 p-3">
          <div><span className={label}>Brand name</span>
            <input className={input} value={brandName} onChange={(e) => setBrandName(e.target.value)} /></div>
          <div><span className={label}>Describe the campaign</span>
            <input className={input} value={description} onChange={(e) => setDescription(e.target.value)} /></div>
          <div><span className={label}>Product category</span>
            <input className={input} placeholder="e.g. pet supplies" value={category}
              onChange={(e) => setCategory(e.target.value)} /></div>
          <p className="text-xs text-slate-400">
            No preset data exists for custom topics: the engine synthesizes matching
            context data first (watch for the Data Synthesis stage).
          </p>
        </div>
      )}

      <div><span className={label}>Objective</span>
        <select className={input} value={objective} onChange={(e) => setObjective(e.target.value)}>
          {OBJECTIVES.map((o) => <option key={o}>{o}</option>)}
        </select></div>

      <div>
        <span className={label}>Budget: ${budget.toLocaleString()}</span>
        <input type="range" min={10000} max={500000} step={5000} value={budget}
          onChange={(e) => setBudget(+e.target.value)} className="w-full accent-indigo-500" />
      </div>

      <div>
        <span className={label}>Duration: {weeks} weeks</span>
        <div className="flex gap-1.5">
          {[2, 4, 8, 12].map((w) => (
            <button key={w} onClick={() => setWeeks(w)}
              className={`flex-1 rounded-md border py-1 text-sm ${weeks === w ? 'border-indigo-400 bg-indigo-50 font-semibold' : 'border-slate-200'}`}>
              {w}
            </button>
          ))}
        </div>
      </div>

      <div>
        <span className={label}>Channels (2-5)</span>
        <div className="flex flex-wrap gap-1.5">
          {CHANNELS.map((ch) => (
            <button key={ch} onClick={() => toggleChannel(ch)}
              className={`rounded-full border px-3 py-1 text-xs ${channels.includes(ch) ? 'border-indigo-400 bg-indigo-500 text-white' : 'border-slate-200 text-slate-600'}`}>
              {ch}
            </button>
          ))}
        </div>
        {!channelsOk && <p className="mt-1 text-xs text-amber-600">pick 2-5 channels</p>}
      </div>

      <div className="space-y-3 rounded-lg bg-slate-50 p-3">
        <span className={label}>Constraints (the Media Buyer can't break these)</span>
        <div><span className="text-xs text-slate-600">Max share per channel: {(maxShare * 100).toFixed(0)}%</span>
          <input type="range" min={0.2} max={1} step={0.05} value={maxShare}
            onChange={(e) => setMaxShare(+e.target.value)} className="w-full accent-indigo-500" /></div>
        <div><span className="text-xs text-slate-600">Min Video share: {(minVideo * 100).toFixed(0)}%</span>
          <input type="range" min={0} max={0.5} step={0.05} value={minVideo}
            onChange={(e) => setMinVideo(+e.target.value)} className="w-full accent-indigo-500" /></div>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={retargeting} onChange={(e) => setRetargeting(e.target.checked)}
            className="accent-indigo-500" /> Require retargeting line item
        </label>
      </div>

      <div className="space-y-3 rounded-lg bg-slate-50 p-3">
        <span className={`${label} flex items-center gap-1.5`}><Palette size={13} /> Creative style (Track B)</span>
        <div className="grid grid-cols-2 gap-2">
          <select className={input} value={style} onChange={(e) => setStyle(e.target.value)}>
            {['minimalist', 'bold', 'premium', 'playful'].map((s) => <option key={s}>{s}</option>)}
          </select>
          <select className={input} value={tone} onChange={(e) => setTone(e.target.value)}>
            {['conversational', 'professional', 'urgent', 'inspirational'].map((t) => <option key={t}>{t}</option>)}
          </select>
        </div>
        <input className={input} placeholder="extra direction (optional)" value={direction}
          onChange={(e) => setDirection(e.target.value)} />
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={genImage} onChange={(e) => setGenImage(e.target.checked)}
            className="accent-indigo-500" />
          <ImageIcon size={14} className="text-slate-400" /> Generate image (Stable Diffusion 3.5 Large)
        </label>
      </div>

      <div className="space-y-2 rounded-lg bg-slate-50 p-3">
        <span className={`${label} flex items-center gap-1.5`}><Puzzle size={13} /> Extra agents (Lab 3)</span>
        {catalog.map((a) => (
          <div key={a.id}>
            <label className="flex items-center gap-2 text-sm text-slate-700" title={a.description}>
              <input type="checkbox" checked={!!enabled[a.id]}
                onChange={(e) => setEnabled({ ...enabled, [a.id]: e.target.checked })}
                className="accent-indigo-500" />
              {a.label}
            </label>
            {a.options?.length && enabled[a.id] ? (
              <select className={`${input} mt-1`} value={optionFor[a.id]}
                onChange={(e) => setOptionFor({ ...optionFor, [a.id]: e.target.value })}>
                {a.options.map((o) => <option key={o}>{o}</option>)}
              </select>
            ) : null}
          </div>
        ))}
        <p className="text-xs text-slate-400">
          Agents in this list are discovered from marketing_engine/agents/extras/. Add a file there and reload this page.
        </p>
      </div>

      <label className="flex items-center gap-2 text-sm text-slate-700"
        title="Off: the run stops after the agents (no DSP campaign, a faster loop for constraint experiments).">
        <input type="checkbox" checked={activate} onChange={(e) => setActivate(e.target.checked)}
          className="accent-indigo-500" />
        <Rocket size={14} className="text-slate-400" /> Launch on the DSP (inactive)
      </label>

      <button
        disabled={!channelsOk || !customOk || running}
        onClick={() =>
          onRun({
            preset, objective, total_budget_usd: budget, duration_weeks: weeks, channels,
            max_channel_share: maxShare, min_video_share: minVideo, require_retargeting: retargeting,
            style, tone, direction, generate_image: genImage, activate, extras,
            ...(preset === 'custom'
              ? { brand_name: brandName.trim(), description: description.trim(), product_category: category.trim() }
              : {}),
          })
        }
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 py-3 font-semibold text-white shadow-md transition hover:opacity-90 disabled:opacity-40"
      >
        <Rocket size={18} /> {running ? 'Agents at work...' : 'Run the engine'}
      </button>
    </aside>
  );
}
