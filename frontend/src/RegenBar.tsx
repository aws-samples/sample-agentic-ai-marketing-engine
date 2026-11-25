// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { ImageIcon, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { api } from './api';
import type { AgentResult } from './api';

const STYLES = ['minimalist', 'bold', 'premium', 'playful'];
const TONES = ['conversational', 'professional', 'urgent', 'inspirational'];

/** Fast-iteration knobs for the Creative agent. Style/tone are structured
 * choices only -- no free-text direction. Regenerate reruns all 3 variants
 * (~2-4s copy) plus the image by default (~4-8s SD3.5), rendered from the
 * picked variant's new image prompt. Uncheck the image box to keep the
 * current image and iterate on copy alone. */
export function RegenBar({
  runId,
  currentStyle,
  currentTone,
  selectedVariant,
  selectedLabel,
  onDone,
  onBusyChange,
}: {
  runId: string;
  currentStyle: string;
  currentTone: string;
  /** Index + angle name of the card the user picked (drives the new image). */
  selectedVariant: number;
  selectedLabel: string;
  onDone: (creative: AgentResult, imageVersion: number, hasImage: boolean,
           imageError?: string | null) => void;
  /** Lets the parent show loading states (prompt panel, agent thoughts) while regenerating. */
  onBusyChange?: (busy: boolean, withImage: boolean) => void;
}) {
  const [style, setStyle] = useState(currentStyle);
  const [tone, setTone] = useState(currentTone);
  // Image regen defaults ON so style/tone changes visibly land on the image too.
  const [regenImage, setRegenImage] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const run = async () => {
    setBusy(true);
    onBusyChange?.(true, regenImage);
    setErr(null);
    try {
      const r = await api.regenCreative(runId, {
        style, tone, direction: '', regenerate_image: regenImage, selected_variant: selectedVariant,
      });
      onDone(r.creative, r.image_version, r.has_image, r.image_error);
    } catch (e: any) {
      setErr(String(e?.message ?? e));
    } finally {
      setBusy(false);
      onBusyChange?.(false, regenImage);
    }
  };

  const pill = (active: boolean) =>
    `rounded-full px-3 py-1 text-xs font-medium transition ${
      active ? 'bg-indigo-500 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
    }`;

  return (
    <div className="rounded-xl border border-indigo-100 bg-gradient-to-r from-indigo-50 to-violet-50 p-3 shadow-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs font-semibold uppercase text-slate-500">Style</span>
        <div className="flex flex-wrap gap-1">
          {STYLES.map((s) => (
            <button key={s} className={pill(style === s)} onClick={() => setStyle(s)} disabled={busy}>
              {s}
            </button>
          ))}
        </div>
        <span className="ml-2 text-xs font-semibold uppercase text-slate-500">Tone</span>
        <div className="flex flex-wrap gap-1">
          {TONES.map((t) => (
            <button key={t} className={pill(tone === t)} onClick={() => setTone(t)} disabled={busy}>
              {t}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-1.5 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={regenImage}
            onChange={(e) => setRegenImage(e.target.checked)}
            className="accent-indigo-500"
            disabled={busy}
          />
          <ImageIcon size={12} className="text-slate-400" /> also regenerate image (~5s, from the {selectedLabel} variant's prompt)
        </label>
        <button
          onClick={run}
          disabled={busy}
          className="ml-auto flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-indigo-500 to-violet-500 px-4 py-1.5 text-sm font-semibold text-white shadow-sm disabled:opacity-40"
        >
          <RefreshCw size={13} className={busy ? 'animate-spin' : ''} />
          {busy ? 'regenerating...' : 'Regenerate creative'}
        </button>
      </div>

      <p className="mt-1.5 text-[11px] text-slate-500">
        Reruns the Creative agent (all 3 variants) with the new style + tone; the new image
        follows the card you picked. Uncheck the image box for a copy-only iteration (~2-3s, no image call).
      </p>
      {err && <p className="mt-1 text-xs text-rose-600">error: {err}</p>}
    </div>
  );
}
