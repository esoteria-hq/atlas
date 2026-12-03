// Find a time as a week (rows of times were too slow to pick from, so it is the
// week view): working hours down the side, the next working days across, the rep's own meetings
// drawn as named blocks and other busy time (guests', the rep's other calendars) hatched, so the
// shape of each day is seen. Every free half hour is a target: hovering shows the meeting's length
// there, a press places it (up to three).
// Atlas's pick is lit in the dot light, so "take Atlas's pick" has an answer on screen, until the
// user picks a time: then only their picks are lit, so what is lit is what would go out.
import { useState } from "react";
import type { Busy } from "../../api/meetings";
import { cn } from "../../lib/utils";
import { clockAt } from "../../../shared/clock-words";
import { type FreeBlock, type FreeDay, WORK_FROM, WORK_TO } from "./free-blocks";

/** Height of half an hour, in pixels. */
const STEP_PX = 18;
const HALF_HOUR = 30 * 60_000;

/** A named stretch of the rep's own day, or busy time with no name (a guest's, or another
 * calendar of the rep's). */
export interface DayBusy extends Busy {
  /** The rep's own meeting's title; none for busy time with no name. */
  title?: string;
}

const keyOf = (b: FreeBlock) => b.start.toISOString();
const topOf = (d: Date) => (d.getHours() + d.getMinutes() / 60 - WORK_FROM) * 2 * STEP_PX;

/** Atlas's pick: the next working day first, mid-morning or mid-afternoon, with room either side. */
export function bestBlock(
  days: readonly FreeDay[],
  busy: readonly Busy[],
  now: number,
): FreeBlock | null {
  let best: { b: FreeBlock; score: number } | null = null;
  const tomorrow = new Date(now);
  tomorrow.setHours(24, 0, 0, 0);
  for (const [i, { blocks }] of days.entries()) {
    for (const b of blocks) {
      const h = b.start.getHours() + b.start.getMinutes() / 60;
      let score = (days.length - i) * 0.6;
      if (b.start.getTime() < tomorrow.getTime()) score -= 3;
      if (h >= 10 && h <= 11.5) score += 3;
      else if (h >= 14 && h <= 16) score += 2;
      else if (h >= 12 && h < 13.5) score -= 1;
      const clear = !busy.some(
        (s) =>
          Date.parse(s.start) < b.end.getTime() + HALF_HOUR &&
          Date.parse(s.end) > b.start.getTime() - HALF_HOUR,
      );
      if (clear) score += 2;
      if (!best || score > best.score) best = { b, score };
    }
  }
  return best?.b ?? null;
}

export function WeekPicker({
  days,
  busy,
  minutes,
  picked,
  pick,
  onToggle,
  max,
}: {
  days: readonly FreeDay[];
  busy: readonly DayBusy[];
  minutes: number;
  picked: readonly FreeBlock[];
  /** Atlas's pick, lit while nothing is picked. */
  pick: FreeBlock | null;
  onToggle: (b: FreeBlock) => void;
  max: number;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const hours = Array.from({ length: WORK_TO - WORK_FROM }, (_, i) => WORK_FROM + i);
  const height = (WORK_TO - WORK_FROM) * 2 * STEP_PX;
  const blockPx = (minutes / 30) * STEP_PX;
  return (
    <div aria-label="Free times" role="group" className="overflow-x-auto">
      <div
        className="grid min-w-[620px] gap-x-1.5"
        style={{ gridTemplateColumns: `44px repeat(${days.length}, minmax(0, 1fr))` }}
      >
        <span />
        {days.map(({ day }) => (
          <span key={day.toDateString()} className="pb-2 text-meta text-ink-2">
            {day.toLocaleDateString("en-US", { weekday: "short" })}{" "}
            <span className="text-ink-3">{day.getDate()}</span>
          </span>
        ))}
        {/* The hours, one label per hour. */}
        <div className="relative" style={{ height }}>
          {hours.map((h) => (
            <span
              key={h}
              className="absolute right-1 -translate-y-1/2 text-faint text-ink-3 tabular-nums"
              style={{ top: (h - WORK_FROM) * 2 * STEP_PX }}
            >
              {h % 12 || 12} {h < 12 ? "am" : "pm"}
            </span>
          ))}
        </div>
        {days.map(({ day, blocks }) => {
          const dayKey = day.toDateString();
          const mine = busy.filter((s) => new Date(s.start).toDateString() === dayKey);
          return (
            <div
              key={dayKey}
              className="relative rounded-inset bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
              style={{
                height,
                backgroundImage: `repeating-linear-gradient(to bottom, transparent 0, transparent ${2 * STEP_PX - 1}px, var(--color-hair-2) ${2 * STEP_PX - 1}px, var(--color-hair-2) ${2 * STEP_PX}px)`,
              }}
              onPointerLeave={() => setHover(null)}
            >
              {/* Taken: the rep's meetings by name, guests' busy time hatched. */}
              {mine.map((s) => {
                const from = new Date(s.start);
                const to = new Date(s.end);
                const top = Math.max(0, topOf(from));
                const bottom = Math.min(height, topOf(to));
                if (bottom <= 0 || top >= height) return null;
                return (
                  <span
                    key={`${s.start}-${s.title ?? "busy"}`}
                    aria-hidden="true"
                    className={cn(
                      "pointer-events-none absolute inset-x-1 overflow-hidden rounded-[6px] px-1.5 pt-0.5 text-[11px] leading-tight",
                      s.title
                        ? "bg-paper-3 text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
                        : "[background:repeating-linear-gradient(-45deg,var(--color-hair-2)_0_2px,transparent_2px_6px)]",
                    )}
                    style={{ top: top + 1, height: Math.max(10, bottom - top - 2) }}
                  >
                    {s.title}
                  </span>
                );
              })}
              {/* Every free half hour a target; the meeting's length shows where it would go. */}
              {blocks.map((b) => {
                const k = keyOf(b);
                const on = picked.some((p) => keyOf(p) === k);
                const full = !on && picked.length >= max;
                return (
                  <button
                    key={k}
                    type="button"
                    aria-pressed={on}
                    disabled={full}
                    aria-label={`${b.start.toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })}, ${clockAt(b.start)} to ${clockAt(b.end)}`}
                    onPointerEnter={() => setHover(k)}
                    onFocus={() => setHover(k)}
                    onClick={() => onToggle(b)}
                    className="absolute inset-x-0 z-[1] cursor-pointer rounded-[6px] outline-none focus-visible:ring-[1.5px] focus-visible:ring-ink"
                    style={{ top: topOf(b.start), height: STEP_PX }}
                  />
                );
              })}
              {/* The hovered spot, the picks, and Atlas's pick, drawn at the meeting's length. */}
              {[
                ...(pick && !picked.length && pick.start.toDateString() === dayKey
                  ? [{ b: pick, kind: "atlas" as const }]
                  : []),
                ...picked
                  .filter((p) => p.start.toDateString() === dayKey)
                  .map((b) => ({ b, kind: "picked" as const })),
                ...blocks
                  .filter((b) => keyOf(b) === hover && !picked.some((p) => keyOf(p) === hover))
                  .map((b) => ({ b, kind: "hover" as const })),
              ].map(({ b, kind }) => {
                // The dot light sits on a wrapper so its dots ring the block, never cover it.
                return (
                  <span
                    key={`${kind}-${keyOf(b)}`}
                    aria-hidden="true"
                    className={cn(
                      "pointer-events-none absolute inset-x-1 z-[2] rounded-[6px]",
                      // Atlas's pick, while nothing is picked, and the user's own picks wear the
                      // same light (live 2026-10-22 picks read as black blocks beside it).
                      (kind === "atlas" || kind === "picked") && "dotlight",
                    )}
                    style={{ top: topOf(b.start) + 1, height: blockPx - 2 }}
                  >
                    <span
                      className={cn(
                        "flex h-full flex-col justify-start overflow-hidden rounded-[6px] px-1.5 pt-0.5 text-[11px] leading-tight tabular-nums",
                        kind === "picked" &&
                          "bg-paper-2 font-medium text-ink ring-[1.5px] ring-ink",
                        kind === "hover" && "bg-paper-2 text-ink ring-[1.5px] ring-ink",
                        kind === "atlas" && "bg-paper-2 text-ink shadow-(--shadow-pop)",
                      )}
                    >
                      <span className="font-medium">{clockAt(b.start)}</span>
                      {kind === "atlas" && blockPx >= 40 && (
                        <span className="text-ink-3">Atlas's pick</span>
                      )}
                    </span>
                  </span>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}
