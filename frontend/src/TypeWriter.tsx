// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useEffect, useState } from 'react';

/** Client-side typewriter animation. Reveals `text` at ~25ms per character.
 * Instantly finishes when text changes so re-renders don't visibly rewind. */
export function TypeWriter({
  text,
  speed = 22,
  className,
}: {
  text: string;
  speed?: number;
  className?: string;
}) {
  const [shown, setShown] = useState(0);

  useEffect(() => {
    setShown(0);
    if (!text) return;
    let i = 0;
    const step = () => {
      // Reveal a small chunk per tick so long paragraphs stay under ~3s total.
      const chunk = Math.max(1, Math.floor(text.length / 120));
      i = Math.min(text.length, i + chunk);
      setShown(i);
      if (i < text.length) window.setTimeout(step, speed);
    };
    const t = window.setTimeout(step, speed);
    return () => window.clearTimeout(t);
  }, [text, speed]);

  return (
    <span className={className}>
      {text.slice(0, shown)}
      {shown < text.length && <span className="inline-block w-1 animate-pulse text-slate-400">▍</span>}
    </span>
  );
}
