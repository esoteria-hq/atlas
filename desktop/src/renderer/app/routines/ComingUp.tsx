// Coming up on Routines (the approved design, 2026-12-06): what Atlas says runs in the next seven
// days (`routine.upcoming`), by the user's day: their routines, each morning brief and each
// pre-meeting brief by its meeting. A calendar Atlas couldn't read is said in a quiet line, so a
// week without briefs is never shown as a week with no meetings.
import { useId } from "react";
import type { Upcoming } from "../../api/routines";
import { clockOf } from "../../lib/time";
import { PAGE_WORDS, dayHeading, runsCounted } from "./routine-words";

const CALENDAR_UNREAD = "Atlas couldn't read your calendar, so no meeting briefs are listed.";
const UNREAD = "Atlas couldn't read what's coming up.";

/** "2026-10-12" as that day on this computer's clock. */
const dayOf = (date: string) => {
  const [year = 0, month = 1, day = 1] = date.split("-").map(Number);
  return new Date(year, month - 1, day);
};

/** The runs to come, a line each, under their day; nothing when none comes and nothing needs
 * saying. */
export function ComingUp({
  upcoming,
  failed,
  now,
}: {
  upcoming: Upcoming | null | undefined;
  failed: boolean;
  now: Date;
}) {
  const heading = useId();
  // A run whose time has passed since Atlas listed it has gone.
  const days = (upcoming?.days ?? [])
    .map((day) => ({ ...day, runs: day.runs.filter((run) => new Date(run.at) >= now) }))
    .filter((day) => day.runs.length > 0);
  const count = days.reduce((n, day) => n + day.runs.length, 0);
  const note = upcoming?.calendarUnread ? CALENDAR_UNREAD : !upcoming && failed ? UNREAD : null;
  if (count === 0 && !note) return null;
  return (
    <section
      aria-labelledby={heading}
      className="flex flex-col gap-1 rounded-[14px] bg-paper-2 px-[18px] pt-4 pb-2 shadow-(--shadow-card)"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h2 id={heading} className="m-0 text-row font-medium">
          {PAGE_WORDS.comingUp}
        </h2>
        {count > 0 && <span className="text-meta text-ink-3">{runsCounted(count)}</span>}
      </div>
      {count > 0 && (
        <ol className="m-0 list-none p-0">
          {days.map((day) => (
            <li
              key={day.date}
              className="flex gap-3 border-t border-hair-2 py-2.5 first:border-t-0"
            >
              <span className="w-[74px] flex-none text-meta font-medium text-ink-3">
                {dayHeading(dayOf(day.date), now)}
              </span>
              <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-1.5 p-0">
                {day.runs.map((run) => (
                  <li key={run.key} className="flex gap-2 text-meta">
                    <span className="w-[56px] flex-none text-ink-3 tabular-nums">
                      {clockOf(new Date(run.at))}
                    </span>
                    <span className="min-w-0 text-ink">{run.name}</span>
                  </li>
                ))}
                {day.more?.map((name) => (
                  <li key={`more ${name}`} className="pl-[64px] text-faint text-ink-3">
                    {name} runs more often that day
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ol>
      )}
      {note && <p className="m-0 pb-2 text-faint text-ink-3">{note}</p>}
    </section>
  );
}
