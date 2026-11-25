// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

// Fixed color per channel so "Video is violet everywhere" across the whole UI.
// Same principle as Google Ads / Meta Ads Manager: muscle memory beats
// palette-per-brand chaos.
export const CHANNEL_COLOR: Record<string, string> = {
  Social: '#6366f1',   // indigo
  Video: '#8b5cf6',    // violet
  Search: '#06b6d4',   // cyan
  Display: '#0ea5e9',  // sky
  Audio: '#10b981',    // emerald
  CTV: '#f59e0b',      // amber
};

export const colorFor = (ch: string): string => CHANNEL_COLOR[ch] ?? '#94a3b8';
