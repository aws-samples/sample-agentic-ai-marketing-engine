// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import type { ReactNode } from 'react';

/** Renders children inside a lightweight device chrome matching the top-allocated
 * channel: phone for Social/Video, tv for CTV, banner for Display, feed default.
 * The frame provides the aspect ratio; children should be `absolute inset-0`. */
export function DeviceFrame({
  variant,
  brand,
  children,
}: {
  variant: string;                     // "phone" | "tv" | "banner" | "feed"
  brand?: string;
  children: ReactNode;
}) {
  if (variant === 'tv') {
    return (
      <div className="flex flex-col items-center">
        <div className="w-full rounded-md border-[6px] border-slate-900 bg-black shadow-lg"
             style={{ aspectRatio: '16 / 9' }}>
          <div className="relative h-full w-full overflow-hidden rounded-sm">{children}</div>
        </div>
        <div className="mt-1 h-2 w-16 rounded-b bg-slate-900" />
        <div className="h-0.5 w-24 rounded-full bg-slate-900" />
      </div>
    );
  }
  if (variant === 'banner') {
    return (
      <div className="w-full overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center gap-1.5 border-b border-slate-100 bg-slate-50 px-2 py-1.5">
          <span className="h-2 w-2 rounded-full bg-rose-400" />
          <span className="h-2 w-2 rounded-full bg-amber-400" />
          <span className="h-2 w-2 rounded-full bg-emerald-400" />
          <div className="ml-2 flex-1 rounded bg-white px-2 py-0.5 text-[10px] font-mono text-slate-400">
            {brand ? `${brand.toLowerCase().replace(/\s+/g, '')}.com` : 'brand.com'}
          </div>
        </div>
        <div className="relative w-full" style={{ aspectRatio: '16 / 9' }}>{children}</div>
      </div>
    );
  }
  if (variant === 'feed') {
    return (
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center gap-2 px-3 py-2">
          <div className="h-6 w-6 rounded-full bg-gradient-to-br from-indigo-400 to-violet-400" />
          <div className="text-xs font-semibold text-slate-700">{brand ?? 'brand'}</div>
          <div className="ml-auto text-xs text-slate-400">Sponsored</div>
        </div>
        <div className="relative w-full" style={{ aspectRatio: '1 / 1' }}>{children}</div>
        <div className="px-3 py-1.5 text-[10px] text-slate-400">Like · Comment · Share</div>
      </div>
    );
  }
  // Default: phone (9:16, portrait)
  return (
    <div className="mx-auto rounded-[1.75rem] border-[8px] border-slate-900 bg-slate-900 shadow-xl"
         style={{ width: 'min(100%, 240px)' }}>
      <div className="relative w-full overflow-hidden rounded-[1.25rem] bg-black"
           style={{ aspectRatio: '9 / 16' }}>
        <div className="absolute left-1/2 top-1 z-20 h-3 w-16 -translate-x-1/2 rounded-full bg-slate-900" />
        {children}
        <div className="absolute bottom-1 left-1/2 z-20 h-1 w-16 -translate-x-1/2 rounded-full bg-white/40" />
      </div>
    </div>
  );
}
