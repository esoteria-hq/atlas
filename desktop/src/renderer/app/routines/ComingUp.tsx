// Coming up on Routines (the approved design, 2026-12-06): the runs of the next seven days, by
// day. Atlas lists no upcoming runs yet, so `projectedRuns` works them out from what the reads
// hold: each routine's next run and the days its schedule names after it, and the morning brief at
// its time each day. The card draws any list of `UpcomingRun`s, so Atlas's own list can take the
// projection's place.
import { useId } from "react";
import type { Routine } from "../../api/routines";
import type { SettingsRead } from "../../api/settings";
import { clockOf } from "../../lib/time";
import { MORNING_BRIEF } from "./MorningBrief";
import { PAGE_WORDS, dayHeading, howOften, runsCounted } from "./routine-words";

/** One run to come: whose, and when. */
export interface UpcomingRun {
  key: string;
  name: string;
  at: Date;
}

/** How far ahead Coming up looks. */
const DAYS_AHEAD = 7;

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** The weekdays a schedule's words name ("Every weekday at 7 am", "Every Friday at 4 pm",
 * "Daily at 06:00"), or null when they name no days (every hour, the 1st of each month). */
function daysOf(words: string): Set<number> | null {
  const said = words.toLowerCase();
  if (/\bevery (weekday|workday|business day)/.test(said)) return new Set([1, 2, 3, 4, 5]);
  if (/\b(every (day|morning|evening|night)|daily)\b/.test(said))
    return new Set([0, 1, 2, 3, 4, 5, 6]);
  const named = WEEKDAYS.flatMap((day, i) => (said.includes(day) ? [i] : []));
  return named.length ? new Set(named) : null;
}

/** The same time `n` days on. */
function daysOn(at: Date, n: number): Date {
  const later = new Date(at);
  later.setDate(later.getDate() + n);
  return later;
}

/** The runs of the next seven days: each routine that is on and not stuck, at its next run and on
 * each later day its schedule names, at the same time; and the morning brief each day at its time,
 * while it is on and its time zone is this computer's (another zone's 6 am is not this clock's). */
export function projectedRuns(
  rows: readonly Routine[],
  settings: Pick<SettingsRead, "morningBrief" | "morningTime" | "timezone"> | null | undefined,
  now: Date,
): UpcomingRun[] {
  const today = new Date(now);
  today.setHours(0, 0, 0, 0);
  const end = daysOn(today, DAYS_AHEAD);
  const ahead = (at: Date) => at >= now && at < end;
  const runs: UpcomingRun[] = [];
  for (const r of rows) {
    if (!r.on || r.stuck || !r.next) continue;
    const next = new Date(r.next);
    if (!ahead(next)) continue;
    runs.push({ key: `${r.id} ${next.toISOString()}`, name: r.name, at: next });
    const days = daysOf(howOften(r));
    for (let at = daysOn(next, 1); days && at < end; at = daysOn(at, 1)) {
      if (days.has(at.getDay()))
        runs.push({ key: `${r.id} ${at.toISOString()}`, name: r.name, at });
    }
  }
  const brief = rows.find((r) => r.id === MORNING_BRIEF);
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const [hour, minute] = (settings?.morningTime ?? "").split(":").map(Number);
  if (
    brief &&
    settings?.morningBrief &&
    hour !== undefined &&
    minute !== undefined &&
    !Number.isNaN(hour) &&
    !Number.isNaN(minute) &&
    (!settings.timezone || settings.timezone === here)
  ) {
    for (let day = 0; day < DAYS_AHEAD; day++) {
      const at = daysOn(today, day);
      at.setHours(hour, minute, 0, 0);
      if (ahead(at)) runs.push({ key: `${brief.id} ${at.toISOString()}`, name: brief.name, at });
    }
  }
  return runs.sort((a, b) => a.at.getTime() - b.at.getTime());
}

/** The runs to come, a line each, under their day; nothing when none comes. */
export function ComingUp({ runs, now }: { runs: readonly UpcomingRun[]; now: Date }) {
  const heading = useId();
  if (runs.length === 0) return null;
  const days = [...new Set(runs.map((run) => run.at.toDateString()))];
  return (
    <section
      aria-labelledby={heading}
      className="flex flex-col gap-1 rounded-[14px] bg-paper-2 px-[18px] pt-4 pb-2 shadow-(--shadow-card)"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h2 id={heading} className="m-0 text-row font-medium">
          {PAGE_WORDS.comingUp}
        </h2>
        <span className="text-meta text-ink-3">{runsCounted(runs.length)}</span>
      </div>
      <ol className="m-0 list-none p-0">
        {days.map((day) => {
          const those = runs.filter((run) => run.at.toDateString() === day);
          const first = those[0];
          if (!first) return null;
          return (
            <li key={day} className="flex gap-3 border-t border-hair-2 py-2.5 first:border-t-0">
              <span className="w-[74px] flex-none text-meta font-medium text-ink-3">
                {dayHeading(first.at, now)}
              </span>
              <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-1.5 p-0">
                {those.map((run) => (
                  <li key={run.key} className="flex gap-2 text-meta">
                    <span className="w-[56px] flex-none text-ink-3 tabular-nums">
                      {clockOf(run.at)}
                    </span>
                    <span className="min-w-0 text-ink">{run.name}</span>
                  </li>
                ))}
              </ul>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
