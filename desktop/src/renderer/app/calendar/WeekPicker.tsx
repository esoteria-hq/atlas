// Find a time as a week: working hours down the side and the next working days across.
import { useState } from "react";
import type { Busy } from "../../api/meetings";
import { cn } from "../../lib/utils";
import { clockIn, dayOf, instantOf, minutesOn, type Zone } from "../../lib/day-clock";
import { dayName, type FreeBlock, type FreeDay, WORK_FROM, WORK_TO } from "./free-blocks";

const STEP_PX = 20;
const HALF_HOUR = 30 * 60_000;

export interface DayBusy extends Busy {
  title?: string;
}

const keyOf = (b: FreeBlock) => b.start.toISOString();
const topOf = (d: Date, zone: Zone) =>
  (minutesOn(d.getTime(), zone) / 60 - WORK_FROM) * 2 * STEP_PX;

export function bestBlock(
  days: readonly FreeDay[],
  busy: readonly Busy[],
  now: number,
  zone?: Zone,
): FreeBlock | null {
  let best: { b: FreeBlock; score: number } | null = null;
  const today = dayOf(now, zone);
  const tomorrow = instantOf(today, 24 * 60, zone);
  for (const [i, { blocks }] of days.entries()) {
    for (const b of blocks) {
      const h = minutesOn(b.start.getTime(), zone) / 60;
      let score = (days.length - i) * 0.6;
      if (b.start.getTime() < tomorrow) score -= 3;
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
  zone,
  busy,
  minutes,
  picked,
  pick,
  onToggle,
  max,
}: {
  days: readonly FreeDay[];
  zone: Zone;
  busy: readonly DayBusy[];
  minutes: number;
  picked: readonly FreeBlock[];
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
          <span
            key={day.toDateString()}
            className="flex flex-col items-center pb-2.5 text-faint text-ink-3"
          >
            {day.toLocaleDateString("en-US", { weekday: "short" })}{" "}
            <span className="font-display text-[20px] leading-[1.15] text-ink">
              {day.getDate()}
            </span>
          </span>
        ))}
        <div className="relative" style={{ height }}>
          {hours.map((h) => (
            <span
              key={h}
              className="absolute right-1 -translate-y-1/2 text-faint text-ink-3"
              style={{ top: (h - WORK_FROM) * 2 * STEP_PX }}
            >
              {h % 12 || 12} {h < 12 ? "am" : "pm"}
            </span>
          ))}
        </div>
        {days.map(({ day, blocks }) => {
          const dayKey = day.toDateString();
          const mine = busy.filter(
            (s) => dayOf(Date.parse(s.start), zone).toDateString() === dayKey,
          );
          return (
            <div
              key={dayKey}
              className="relative overflow-hidden rounded-inset bg-paper"
              style={{
                height,
                backgroundImage: `repeating-linear-gradient(to bottom, transparent 0, transparent ${2 * STEP_PX - 1}px, var(--color-hair-2) ${2 * STEP_PX - 1}px, var(--color-hair-2) ${2 * STEP_PX}px)`,
              }}
              onPointerLeave={() => setHover(null)}
            >
              {mine.map((s) => {
                const from = new Date(s.start);
                const to = new Date(s.end);
                const top = Math.max(0, topOf(from, zone));
                const bottom = Math.min(height, topOf(to, zone));
                if (bottom <= 0 || top >= height) return null;
                return (
                  <span
                    key={`${s.start}-${s.title ?? "busy"}`}
                    aria-hidden="true"
                    className={cn(
                      "pointer-events-none absolute inset-x-1 overflow-hidden rounded-[6px] px-1.5 pt-0.5 text-[11px] leading-tight",
                      // Taken time is printed; a name stands on paper of its own.
                      "text-ink-3 [background-image:radial-gradient(circle,currentColor_0.9px,transparent_1.2px)] [background-size:4px_4px]",
                    )}
                    style={{ top: top + 1, height: Math.max(10, bottom - top - 2) }}
                  >
                    {/* As many whole lines of its name as the block is tall, never half of one. */}
                    <span
                      className="line-clamp-1 w-fit rounded-[4px] bg-paper px-1 text-ink-2 empty:hidden"
                      style={{ WebkitLineClamp: Math.max(1, Math.floor((bottom - top - 4) / 14)) }}
                    >
                      {s.title}
                    </span>
                  </span>
                );
              })}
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
                    aria-label={`${dayName(b.start, zone)}, ${clockIn(b.start.getTime(), zone)} to ${clockIn(b.end.getTime(), zone)}`}
                    onPointerEnter={() => setHover(k)}
                    onFocus={() => setHover(k)}
                    onClick={() => onToggle(b)}
                    className="absolute inset-x-0 z-[1] cursor-pointer rounded-[6px] outline-none focus-visible:ring-[1.5px] focus-visible:ring-ink"
                    style={{ top: topOf(b.start, zone), height: STEP_PX }}
                  />
                );
              })}
              {[
                ...(pick &&
                !picked.length &&
                dayOf(pick.start.getTime(), zone).toDateString() === dayKey
                  ? [{ b: pick, kind: "atlas" as const }]
                  : []),
                ...picked
                  .filter((p) => dayOf(p.start.getTime(), zone).toDateString() === dayKey)
                  .map((b) => ({ b, kind: "picked" as const })),
                ...blocks
                  .filter((b) => keyOf(b) === hover && !picked.some((p) => keyOf(p) === hover))
                  .map((b) => ({ b, kind: "hover" as const })),
              ].map(({ b, kind }) => {
                return (
                  <span
                    key={`${kind}-${keyOf(b)}`}
                    aria-hidden="true"
                    className={cn(
                      "pointer-events-none absolute inset-x-1 z-[2] rounded-[6px]",
                      (kind === "atlas" || kind === "picked") && "dotlight",
                    )}
                    style={{ top: topOf(b.start, zone) + 1, height: blockPx - 2 }}
                  >
                    <span
                      className={cn(
                        "flex h-full flex-col justify-start overflow-hidden rounded-[6px] px-1.5 pt-0.5 text-[11px] leading-tight",
                        kind !== "hover" && "bg-ink font-medium text-paper-2",
                        kind === "hover" && "bg-paper-2 text-ink ring-[1.5px] ring-ink",
                      )}
                    >
                      <span className="truncate font-medium">
                        {clockIn(b.start.getTime(), zone)}
                        {kind === "atlas" && <span className="font-normal"> Atlas's pick</span>}
                      </span>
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
