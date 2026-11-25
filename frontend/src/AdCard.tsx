// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { Check } from 'lucide-react';
import { DeviceFrame } from './DeviceFrame';
import type { Variant } from './api';

/** Compose an ad card: brand image (in a device frame), copy overlay with a
 * palette-derived color band, angle badge, CTA pill, and a "Pick this variant"
 * button. All three cards on the Creative tab render this component; the
 * Localization card on the Extras tab reuses it read-only (no onPick) to show the
 * transcreated copy on the same image and palette as the source variant. */
export function AdCard({
  variant,
  frame,
  brand,
  imageSrc,
  imageError,
  palette,
  selected,
  onPick,
}: {
  variant: Variant;
  frame: string;
  brand: string;
  imageSrc: string | null;
  imageError?: string;
  palette: string[];
  selected: boolean;
  /** Omit for a read-only preview: no pick button, full opacity. */
  onPick?: () => void;
}) {
  // Band = darkest palette color (deterministic contrast against white text).
  // Palettes often list the accent LAST, so blindly using palette[-1] gave us
  // bright colors as the text background -- the readability bug we're fixing.
  const bandColor = pickDarkest(palette);
  const accentColor = pickAccent(palette, bandColor);

  // Auto-contrast text colors, computed against the ACTUAL backgrounds the text
  // sits on (solid band for headline/tagline, solid accent pill for the CTA).
  const textOnBand = isDarkHex(bandColor) ? '#ffffff' : '#0f172a';
  const textOnAccent = isDarkHex(accentColor) ? '#ffffff' : '#0f172a';
  // Subtle inverse-color shadow for extra safety at the band's soft top edge.
  const textShadow =
    textOnBand === '#ffffff'
      ? '0 1px 2px rgba(0,0,0,0.55)'
      : '0 1px 2px rgba(255,255,255,0.55)';

  return (
    <div
      className={`flex flex-col rounded-2xl border p-3 transition ${
        selected
          ? 'border-indigo-400 bg-indigo-50/40 shadow-md'
          : onPick
            ? 'border-slate-200 bg-white opacity-80 hover:opacity-100'
            : 'border-slate-200 bg-white'
      }`}
    >
      {/* Angle badge above the frame. Uses the accent tint on a white card,
          so text color is picked against WHITE (near-black is always safe). */}
      <div className="mb-2 flex items-center gap-2">
        <span
          className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide"
          style={{ backgroundColor: accentColor + '22', color: bandColor }}
        >
          {variant.angle}
        </span>
        {selected && (
          <span className="inline-flex items-center gap-1 rounded-full bg-indigo-500 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
            <Check size={10} /> selected
          </span>
        )}
      </div>

      <DeviceFrame variant={frame} brand={brand}>
        {imageSrc ? (
          <img
            src={imageSrc}
            alt="creative"
            className="absolute inset-0 h-full w-full object-cover object-top"
          />
        ) : (
          <div className="absolute inset-0 flex items-center justify-center bg-gradient-to-br from-slate-100 to-slate-200 p-3 text-center text-[10px] text-slate-400">
            {imageError ? `image unavailable: ${imageError}` : 'image not generated'}
          </div>
        )}
        {/* Bottom overlay = soft top edge + solid band. Splitting the fade off
            into its own 10px strip means the actual text container is 100%
            opaque band color, so contrast is deterministic. */}
        <div className="absolute inset-x-0 bottom-0">
          <div
            className="h-2.5 w-full"
            style={{
              background: `linear-gradient(180deg, ${bandColor}00 0%, ${bandColor}ff 100%)`,
            }}
          />
          <div
            className="flex flex-col gap-1 px-3 pb-3 pt-2"
            style={{ background: bandColor, color: textOnBand }}
          >
            <div
              className="text-[13px] font-bold leading-tight"
              style={{ color: textOnBand, textShadow }}
            >
              {variant.headline}
            </div>
            <div
              className="text-[10px] leading-tight opacity-95"
              style={{ color: textOnBand, textShadow }}
            >
              {variant.tagline}
            </div>
            <button
              className="mt-1 self-start rounded-full px-2.5 py-1 text-[10px] font-semibold shadow"
              style={{ backgroundColor: accentColor, color: textOnAccent }}
            >
              {variant.cta}
            </button>
          </div>
        </div>
      </DeviceFrame>

      {/* Below the frame: channel copy peek + pick button */}
      <div className="mt-3 space-y-1.5 text-xs text-slate-600">
        {Object.entries(variant.channel_copy).slice(0, 2).map(([ch, copy]) => (
          <div key={ch} className="flex gap-1.5">
            <span className="min-w-14 font-semibold text-slate-500">{ch}</span>
            <span className="flex-1 line-clamp-2 text-slate-600">{copy}</span>
          </div>
        ))}
      </div>

      {onPick && (
        <button
          onClick={onPick}
          disabled={selected}
          className={`mt-3 rounded-lg px-3 py-1.5 text-sm font-semibold transition ${
            selected
              ? 'bg-indigo-100 text-indigo-700'
              : 'bg-slate-100 text-slate-700 hover:bg-indigo-500 hover:text-white'
          }`}
        >
          {selected ? 'Selected for activation' : 'Pick this variant'}
        </button>
      )}
    </div>
  );
}

// -------------------------------------------------------------- color helpers

/** Perceptual luminance (Rec. 601). Range: 0 (black) to 255 (white). */
function luminance(hex: string): number {
  const h = hex.replace('#', '');
  if (h.length !== 6) return 128;
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return 0.299 * r + 0.587 * g + 0.114 * b;
}

/** HSL-ish saturation (max-min channel spread). Range 0..1. */
function saturation(hex: string): number {
  const h = hex.replace('#', '');
  if (h.length !== 6) return 0;
  const r = parseInt(h.slice(0, 2), 16) / 255;
  const g = parseInt(h.slice(2, 4), 16) / 255;
  const b = parseInt(h.slice(4, 6), 16) / 255;
  return Math.max(r, g, b) - Math.min(r, g, b);
}

function isDarkHex(hex: string): boolean {
  return luminance(hex) < 140;
}

/** Pick the darkest palette color for the text band. If every color is very
 * light (luminance > 200), fall back to a neutral slate so text stays readable. */
function pickDarkest(palette: string[]): string {
  if (palette.length === 0) return '#1e293b';
  const sorted = [...palette].sort((a, b) => luminance(a) - luminance(b));
  return luminance(sorted[0]) < 200 ? sorted[0] : '#1e293b';
}

/** Accent color for the CTA pill: the most saturated palette entry that
 * isn't the band and isn't near-white. Neutral violet fallback. */
function pickAccent(palette: string[], bandColor: string): string {
  const candidates = palette
    .filter((h) => h.toLowerCase() !== bandColor.toLowerCase())
    .filter((h) => luminance(h) < 240);         // drop near-whites
  if (candidates.length === 0) {
    return palette.find((h) => h.toLowerCase() !== bandColor.toLowerCase()) ?? '#8b5cf6';
  }
  return candidates.sort((a, b) => saturation(b) - saturation(a))[0];
}
