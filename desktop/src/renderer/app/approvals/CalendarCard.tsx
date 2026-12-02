// A calendar card's body: the change exactly as it would be made and who would be told (past a few
// guests, as the one line a meeting's page gives them, everyone under See all), and the
// fields the user may change. Every time names its zone: the user's time zone the card was
// proposed in, and beside it another zone the change concerns (docs/adr/
// 2026-10-12-the-reps-clock-follows-their-computer.md).
import { useId, useLayoutEffect, useRef, useState } from "react";
import { useDraftFields } from "../../store/card-drafts";
import { Icon } from "../../components/icon";
import type { CalendarChange, CalendarEdits } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { Field, Lines, revisedLabels } from "./card-parts";
import { CardMainKey } from "../../components/card-frame";
import { ManyGuests } from "../calendar";

const RESPONSES: Record<string, string> = {
  accepted: "Accept",
  declined: "Decline",
  tentative: "Maybe",
};

function heading(change: CalendarChange): string {
  switch (change.action) {
    case "create":
      return "New meeting";
    case "update":
      return "Change to a meeting";
    case "cancel":
      // Someone else's meeting is declined, which tells only its organizer.
      return change.declines ? "Decline meeting (its organizer is told)" : "Cancel meeting";
    case "respond":
      return `Reply to invite: ${RESPONSES[change.response ?? ""] ?? change.response}`;
  }
}

const DAY: Intl.DateTimeFormatOptions = { weekday: "short", month: "short", day: "numeric" };

/** A moment on the clock of `zone` (this computer's when "" or a zone it doesn't know): its day
 * ("Mon, Nov 2"), its time ("9:15 am") and the zone's short name ("EST", else "GMT+5:30"). */
function onClock(moment: Date, zone: string): { day: string; clock: string; zone: string } {
  let options: Intl.DateTimeFormatOptions = zone ? { timeZone: zone } : {};
  try {
    new Intl.DateTimeFormat("en-US", options);
  } catch {
    options = {};
  }
  const parts = new Intl.DateTimeFormat("en-US", {
    ...options,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZoneName: "short",
  }).formatToParts(moment);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((each) => each.type === type)?.value ?? "";
  return {
    day: moment.toLocaleDateString("en-US", { ...DAY, ...options }),
    clock: `${part("hour")}:${part("minute")} ${part("dayPeriod").toLowerCase()}`,
    zone: part("timeZoneName"),
  };
}

/** "Mon, Nov 2, 9:15 am to 9:45 am EST" on the clock of `zone`, with the end's day when it ends
 * on another; without the start's day when `day` is false. */
function span(from: Date, to: Date, zone: string, day = true): string {
  const a = onClock(from, zone);
  const begins = day ? `${a.day}, ${a.clock}` : a.clock;
  if (Number.isNaN(to.getTime())) return `${begins} ${a.zone}`;
  const b = onClock(to, zone);
  return `${begins} to ${b.day === a.day ? b.clock : `${b.day}, ${b.clock}`} ${b.zone}`;
}

/** Like "Mon, Nov 2, 9:15 am to 9:45 am EST (6:15 am to 6:45 am PST)" (the app's own words: no
 * dash, lowercase am/pm): on the clock of the card's zone, then of `other` when there is one
 * (with its day when that differs); an all-day event by its days ("Wed, Oct 15", "Wed, Oct 15 to
 * Fri, Oct 17"), which have no zone. */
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

/** A value an update changes, with what it was ("none" for one it clears). */
function was(now: string, before: string | undefined): string {
  if (before === undefined || !before || before === now) return now;
  return `${now || "none"} (was ${before})`;
}

/** Whether a note plainly runs past one line, before it is measured: more than one line of its
 * own, or more words than a card's line holds. */
const noteRunsOn = (note: string) => note.includes("\n") || note.length > NOTE_CHARS;
const NOTE_CHARS = 90;

/** A note's first line, clamped, the whole in its title and accessible name; says when the
 * clamp hid some of it. */
function OneLine({ words, onLong }: { words: string; onLong: () => void }) {
  const ref = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const line = ref.current;
    if (line && line.scrollHeight > line.clientHeight + 1) onLong();
  });
  return (
    <span ref={ref} title={words} aria-label={words} className="line-clamp-1">
      {firstLineOf(words)}
    </span>
  );
}

/** R198: a note cut to its first line ends in an ellipsis character, so nobody takes one line
 * for the whole note; a note of one short line is drawn whole. */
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
  /** The account the card acts for, which is the user and so no guest. */
  account?: string | null;
  /** The fields this revision changed, marked (`changed_in_revision`). */
  changed?: readonly string[];
}) {
  const before = change.before ?? undefined;
  const zone = change.zone ?? "";
  const now = when(change.start, change.end, change.all_day, zone, change.other_zone);
  const then = before
    ? when(before.start, before.end, change.all_day, zone, change.other_zone)
    : undefined;
  // Said once (the user, 2026-11-06): the card's heading names the meeting and what happens to it,
  // so no line repeats either; a new title shows only when the change renames it, and a moved
  // meeting's old time is struck through before its new one.
  const renamed = before?.title && before.title !== change.title ? change.title : "";
  // A note longer than one line shows its first line in sight and the whole under Details.
  const [long, setLong] = useState(false);
  const longNote = long || noteRunsOn(change.description);
  return (
    <div className="flex flex-col gap-1">
      <Lines
        // What the yes changes and what reaches the guests stays in sight (R38, R198): a rename,
        // when, who, who is taken off, the place whenever the guests will see one they have not
        // seen (a new invite, a place that moves), and the note's first line; the call, an existing
        // meeting's unchanged place and the rest of a long note fold.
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
                also={account}
                few={change.attendees.join(", ")}
              />
            ),
          ],
          // Taken off an update's guests, who are told.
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

/** Grok Bot's invite "with the user's day around it": the user's other events that day, soonest
 * first, the meeting in its place among them, folded under "Your day" until opened, as Grok Bot's
 * Details is. */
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
            <span className="tabular-nums">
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

/** "YYYY-MM-DDTHH:mm" on the rep's clock, as a datetime-local field holds it. */
function local(iso: string): string {
  const moment = new Date(iso);
  if (Number.isNaN(moment.getTime())) return "";
  const shifted = new Date(moment.getTime() - moment.getTimezoneOffset() * 60_000);
  return shifted.toISOString().slice(0, 16);
}

/** The change's fields as the rep edits them; Approve sends only the ones they changed. */
export function CalendarEditor({
  change,
  disabled,
  yes,
  onYes,
  onCancel,
}: {
  change: CalendarChange;
  disabled: boolean;
  yes: string;
  onYes: (edits: CalendarEdits) => void;
  onCancel: () => void;
}) {
  const proposed = {
    title: change.title,
    start: local(change.start),
    end: local(change.end),
    attendees: change.attendees.join(", "),
    location: change.location,
    description: change.description,
  };
  const [draft, setDraft] = useDraftFields(proposed);
  const changed = (): CalendarEdits => {
    const edits: CalendarEdits = {};
    for (const name of ["title", "location", "description"] as const)
      if (draft[name] !== proposed[name]) edits[name] = draft[name];
    for (const name of ["start", "end"] as const)
      if (draft[name] !== proposed[name] && draft[name])
        edits[name] = new Date(draft[name]).toISOString();
    if (draft.attendees !== proposed.attendees)
      edits.attendees = draft.attendees
        .split(",")
        .map((address) => address.trim())
        .filter(Boolean);
    return edits;
  };
  const field = (name: keyof typeof draft, label: string, type = "text") => (
    <Field
      label={label}
      type={type}
      value={draft[name]}
      onChange={(value) => setDraft({ ...draft, [name]: value })}
    />
  );
  return (
    <div className="flex flex-col gap-2">
      <p className="font-medium">{heading(change)}</p>
      {field("title", "Title")}
      {change.action !== "cancel" && change.action !== "respond" && (
        <>
          {/* The fields hold this computer's clock, so they name its zone. */}
          {field("start", `Starts (${onClock(new Date(change.start), "").zone})`, "datetime-local")}
          {field("end", `Ends (${onClock(new Date(change.end), "").zone})`, "datetime-local")}
          {field("attendees", "Guests")}
          {field("location", "Where")}
          {/* Outlook gives only a cut preview of the notes: changing them would replace them. */}
          {!change.notes_cut && field("description", "Notes")}
        </>
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <CardMainKey disabled={disabled} onClick={() => onYes(changed())}>
          {yes}
        </CardMainKey>
      </div>
    </div>
  );
}
