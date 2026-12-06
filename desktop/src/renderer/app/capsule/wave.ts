// The capsule's wave: one smoothed mic level drawn through a fixed dome of 14 bars.
import { useRef, useState } from "react";

export const BAR_COUNT = 14;
const LANE_PX = 14;
const BAR_MIN_PX = 3;
const TICK_MS = 50;
const RELEASE = 0.8;

const DOME: readonly number[] = Array.from(
  { length: BAR_COUNT },
  (_, i) => 0.25 + 0.75 * Math.sin((Math.PI * (i + 0.5)) / BAR_COUNT),
);

function clampLevel(level: number): number {
  return Number.isFinite(level) ? Math.max(0, Math.min(1, level)) : 0;
}

export function settleLevel(previous: number, next: number): number {
  const [from, to] = [clampLevel(previous), clampLevel(next)];
  return to >= from ? to : Math.max(to, from * RELEASE);
}

export function barHeights(level: number): number[] {
  const clamped = clampLevel(level);
  return DOME.map((weight) => BAR_MIN_PX + Math.round(clamped * weight * (LANE_PX - BAR_MIN_PX)));
}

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
