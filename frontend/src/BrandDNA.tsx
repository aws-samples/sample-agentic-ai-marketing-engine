// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { AlertOctagon, Palette, Sparkles } from 'lucide-react';

/** The Brand DNA strip: what grounds every creative decision. Rendered at the
 * top of the Creative tab so users can SEE that editing the .md changes the
 * output (Track B). Everything here is parsed from data/brand_guidelines/<brand>.md. */
export function BrandDNA({
  palette,
  hardRules,
  style,
  tone,
  topChannel,
  aspect,
}: {
  palette: string[];
  hardRules: string[];
  style: string;
  tone: string;
  topChannel: string;
  aspect: string;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <Palette size={14} className="text-slate-400" />
          <span className="text-xs font-semibold uppercase text-slate-500">Palette</span>
          <div className="flex gap-1">
            {palette.length === 0 && <span className="text-xs text-slate-400">not set</span>}
            {palette.map((c) => (
              <span
                key={c}
                title={c}
                className="h-5 w-5 rounded-full border border-slate-200 shadow-sm"
                style={{ backgroundColor: c }}
              />
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2">
          <Sparkles size={14} className="text-slate-400" />
          <span className="text-xs font-semibold uppercase text-slate-500">Style</span>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
            {style}
          </span>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
            {tone}
          </span>
        </div>

        <div className="ml-auto flex items-center gap-2 rounded-full bg-slate-900 px-3 py-1 text-xs font-medium text-white">
          Framed for {topChannel} · {aspect}
        </div>
      </div>

      {hardRules.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <AlertOctagon size={12} className="text-amber-500" />
          <span className="text-[10px] font-semibold uppercase text-slate-500">Hard rules</span>
          {hardRules.map((r) => (
            <span
              key={r}
              className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] text-amber-800"
              title={r}
            >
              {r.length > 60 ? r.slice(0, 57) + '…' : r}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
