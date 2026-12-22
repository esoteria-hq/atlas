// A calendar card's body: the change as it would be made and who is told.
// Every time names its zone (docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md).
import { clockWords } from "../../../shared/clock-words";
import { useEffectEvent, useId, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "../../components/icon";
import type { CalendarChange } from "../../../contract/generated";
import { Lines, revisedLabels } from "./card-parts";
import { ManyGuests } from "../calendar";

const DAY: Intl.DateTimeFormatOptions = { weekday: "short", month: "short", day: "numeric" };

function onClock(moment: Date, zone: string): { day: string; clock: string; zone: string } {
  let options: Intl.DateTimeFormatOptions = zone ? { timeZone: zone } : {};
  try {
    Intl.DateTimeFormat("en-US", options);
  } catch {
    options = {};
  }
  const parts = new Intl.DateTimeFormat("en-US", {
    ...options,
    hour: "numeric",
    minute: "2-digit",
    hourCycle: "h23",
    timeZoneName: "short",
  }).formatToParts(moment);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((each) => each.type === type)?.value ?? "";
  return {
    day: moment.toLocaleDateString("en-US", { ...DAY, ...options }),
    clock: clockWords(Number(part("hour")), Number(part("minute"))),
    zone: part("timeZoneName"),
  };
}

function span(from: Date, to: Date, zone: string, day = true): string {
  const a = onClock(from, zone);
  const begins = day ? `${a.day}, ${a.clock}` : a.clock;
  if (Number.isNaN(to.getTime())) return `${begins} ${a.zone}`;
  const b = onClock(to, zone);
  return `${begins} to ${b.day === a.day ? b.clock : `${b.day}, ${b.clock}`} ${b.zone}`;
}

function when(
  start: string,
  end: string,
  allDay = false,
  zone = "",
  other?: string | null,
): string {
  const from = new Date(start);
  const to = new Date(end);
  if (Number.isNaN(from.getTime())) return start;
  if (allDay) {
    // An all-day event runs from midnight UTC of its first day to that of the day after its last.
    const days = (moment: Date) => moment.toLocaleDateString("en-US", { ...DAY, timeZone: "UTC" });
    const last = new Date(to.getTime() - 86_400_000);
    if (Number.isNaN(to.getTime()) || last.getTime() <= from.getTime()) return days(from);
    return `${days(from)} to ${days(last)}`;
  }
  const shown = span(from, to, zone);
  if (!other) return shown;
  const sameDay = onClock(from, other).day === onClock(from, zone).day;
  return `${shown} (${span(from, to, other, !sameDay)})`;
}

function was(now: string, before: string | undefined): string {
  if (before === undefined || !before || before === now) return now;
  return `${now || "none"} (was ${before})`;
}

const noteRunsOn = (note: string) => note.includes("\n") || note.length > NOTE_CHARS;
const NOTE_CHARS = 90;

function OneLine({ words, onLong }: { words: string; onLong: () => void }) {
  const ref = useRef<HTMLSpanElement>(null);
  const report = useEffectEvent(onLong);
  useLayoutEffect(() => {
    const line = ref.current;
    if (line && line.scrollHeight > line.clientHeight + 1) report();
  }, [words]);
  return (
    <span ref={ref} title={words} aria-label={words} className="line-clamp-1">
      {firstLineOf(words)}
    </span>
  );
}

/** A note cut to its first line ends in "…"; a note of one short line comes back whole. */
export function firstLineOf(note: string): string {
  if (!noteRunsOn(note)) return note;
  const first = (note.split("\n")[0] ?? "").trimEnd();
  const cut = first.length > NOTE_CHARS ? first.slice(0, NOTE_CHARS - 1).trimEnd() : first;
  return `${cut}…`;
}

export function CalendarShown({
  change,
  account,
  changed,
}: {
  change: CalendarChange;
  account?: string | null | undefined;
  changed?: readonly string[] | undefined;
}) {
  const before = change.before ?? undefined;
  const zone = change.zone ?? "";
  const now = when(change.start, change.end, change.all_day, zone, change.other_zone);
  const then = before
    ? when(before.start, before.end, change.all_day, zone, change.other_zone)
    : undefined;
  const renamed = before?.title && before.title !== change.title ? change.title : "";
  const [long, setLong] = useState(false);
  const longNote = long || noteRunsOn(change.description);
  return (
    <div className="flex flex-col gap-1">
      <Lines
        atFold={[
          "Renamed to",
          "When",
          "Guests",
          "Taken off",
          ...(!before || before.location !== change.location ? ["Where"] : []),
          "Notes",
        ]}
        marked={revisedLabels(changed)}
        alsoFolded={longNote ? [["Notes", change.description]] : []}
        lines={[
          ["Renamed to", renamed],
          [
            "When",
            then && then !== now ? (
              <>
                <s className="text-ink-3">{then}</s> → {now}
              </>
            ) : (
              now
            ),
          ],
          [
            "Guests",
            change.attendees.length > 0 && (
              <ManyGuests
                attendees={change.attendees}
                also={account ?? null}
                few={change.attendees.join(", ")}
              />
            ),
          ],
          ["Taken off", (change.removed ?? []).join(", ")],
          ["Call", change.conference ? "A call link is added" : ""],
          ["Where", was(change.location, before?.location)],
          [
            "Notes",
            change.description && (
              <OneLine words={change.description} onLong={() => setLong(true)} />
            ),
          ],
        ]}
      />
      {(change.day ?? []).length > 0 && <YourDay change={change} zone={zone} />}
    </div>
  );
}

function YourDay({ change, zone }: { change: CalendarChange; zone: string }) {
  const [open, setOpen] = useState(false);
  const foldId = useId();
  const meeting = { ...change, all_day: change.all_day ?? false, mine: true };
  const day = [...(change.day ?? []).map((event) => ({ ...event, mine: false })), meeting].sort(
    (a, b) => new Date(a.start).getTime() - new Date(b.start).getTime(),
  );
  const clock = (moment: string) => onClock(new Date(moment), zone).clock;
  return (
    <section className="flex flex-col gap-1 pt-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={foldId}
        onClick={() => setOpen(!open)}
        className="flex w-fit items-center gap-1 text-meta text-ink-3 hover:text-ink-2"
      >
        Your day
        <Icon
          name="down"
          size="s"
          className={`flex-none transition-transform motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
        />
      </button>
      <ol
        id={foldId}
        hidden={!open}
        aria-label="Your day"
        className="m-0 flex list-none flex-col gap-0.5 p-0 text-meta"
      >
        {day.map((event) => (
          <li
            key={`${event.start}-${event.title}`}
            className={event.mine ? "font-medium text-ink" : "text-ink-2"}
          >
            <span>
              {event.all_day ? "All day" : `${clock(event.start)} to ${clock(event.end)}`}
            </span>{" "}
            {event.title}
            {event.mine && " (this meeting)"}
          </li>
        ))}
      </ol>
    </section>
  );
}
