// The capsule's wave (old Atlas renderer/lib/pill-wave.ts, ADR-345): one smoothed mic level drawn
// through a fixed dome, 14 bars in a 14px lane. Every bar stays put; the dome swells with the voice
// and breathes down in silence. The bar count is the capsule's width, the same in every state.
import { useRef, useState } from "react";

export const BAR_COUNT = 14;
/** The lane's height: the tallest a bar may be (px). */
const LANE_PX = 14;
/** A silent bar is still a bar (px). */
const BAR_MIN_PX = 3;
/** The wave moves at old Atlas's 20 levels a second; the mic's blocks come every 8 ms. */
const TICK_MS = 50;
/** How much of a falling level survives each tick: a shout walks down to rest in about 0.7 s. */
const RELEASE = 0.8;

/** Centre bars carry the voice and edge bars trail it; symmetric, so the dome never travels. */
const DOME: readonly number[] = Array.from(
  { length: BAR_COUNT },
  (_, i) => 0.25 + 0.75 * Math.sin((Math.PI * (i + 0.5)) / BAR_COUNT),
);

/** A level into 0..1; NaN (an empty block) is silence, never a `NaNpx` bar. */
function clampLevel(level: number): number {
  return Number.isFinite(level) ? Math.max(0, Math.min(1, level)) : 0;
}

/** Folds the newest level into the smoothed one: a rise lands at once, a fall relaxes. */
export function settleLevel(previous: number, next: number): number {
  const [from, to] = [clampLevel(previous), clampLevel(next)];
  return to >= from ? to : Math.max(to, from * RELEASE);
}

/** Each bar's height in px for a 0..1 level: silence rests every bar at the floor. */
export function barHeights(level: number): number[] {
  const clamped = clampLevel(level);
  return DOME.map((weight) => BAR_MIN_PX + Math.round(clamped * weight * (LANE_PX - BAR_MIN_PX)));
}

/**
 * The wave's level: `hear` takes each of the mic's levels and keeps the loudest of every tick;
 * `rest` puts the wave back at silence (a press that is no longer listening).
 */
export function useWaveLevel(): {
  level: number;
  hear: (level: number) => void;
  rest: () => void;
} {
  const [level, setLevel] = useState(0);
  const tick = useRef({ at: 0, loudest: 0 });
  const hear = (next: number) => {
    const now = performance.now();
    tick.current.loudest = Math.max(tick.current.loudest, clampLevel(next));
    if (now - tick.current.at < TICK_MS) return;
    const loudest = tick.current.loudest;
    tick.current = { at: now, loudest: 0 };
    setLevel((previous) => settleLevel(previous, loudest));
  };
  const rest = () => {
    tick.current = { at: 0, loudest: 0 };
    setLevel(0);
  };
  return { level, hear, rest };
}
