// A calendar card's body: the change as it would be made and who is told. While it waits its day is
// picked, its hour slid along that day, its guests taken off and added, where they stand.
// Every time names its zone (docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md).
import { clockWords } from "../../../shared/clock-words";
import { useId, useState } from "react";
import { Icon } from "../../components/icon";
import type { CalendarChange, CalendarDayEvent, CalendarEdits } from "../../../contract/generated";
import { useMeetings } from "../../api/meetings";
import { DayLeaf } from "../../components/face";
import { Button } from "../../components/ui/button";
import { DateField } from "../../components/ui/date-field";
import { useRepZone } from "../../api/settings";
import { dayEndIn, dayKeyIn, dayStartIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useDraftFields } from "../../store/card-drafts";
import { FaceStack } from "./card-people";
import { WholeWords } from "../../components/whole-words";
import { Changed, Lines, revisedLabels } from "./card-parts";
import { DayStrip, hourIn, type Slot, slotIn } from "./day-strip";
import { LineInput, PeopleLine, TitleInput, WordsLine } from "./edit-line";
import { type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";
import { endOf, isAllDay, ManyGuests, meetingName, ONE_BY_ONE, startOf } from "../calendar";
import { PRESS_ROOM } from "../../components/ui/press-room";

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

/** A meeting made or moved, whose fields are the user's to change; a cancel and an answer to an
 * invite stand as they are. */
export const changesMeeting = ({ action }: CalendarChange): boolean =>
  action === "create" || action === "update";

const HOUR = 3_600_000;

/** `moment` some days on, at the same time of day in `zone` whatever its clocks did between. */
function daysOn(moment: string, days: number, zone: string): number {
  const at = Date.parse(moment) + days * 24 * HOUR;
  const drift = (hourIn(moment, zone) ?? 0) - (hourIn(new Date(at).toISOString(), zone) ?? 0);
  return at + (drift > 12 ? drift - 24 : drift < -12 ? drift + 24 : drift) * HOUR;
}

interface Changing {
  /** Some of it is no longer as Atlas proposed. */
  moved: boolean;
  set: (
    fields: Partial<Record<"title" | "start" | "end" | "location" | "description", string>>,
  ) => void;
  putBack: () => void;
  setGuests: (guests: string[]) => void;
  onTyping: (typing: boolean) => void;
}

/** The card's fields as they are changed on it; its yes sends only the ones the user changed. A
 * cancel and an answer to an invite can't be changed, only said again in words. */
export function CalendarInPlace({
  change,
  account,
  report,
  onSend,
  marked,
}: InPlaceProps & { change: CalendarChange; account?: string | null | undefined }) {
  const [typing, setTyping] = useState(false);
  const proposed = {
    title: change.title,
    start: change.start,
    end: change.end,
    attendees: change.attendees.join("\n"),
    location: change.location,
    description: change.description,
  };
  const [draft, setDraft] = useDraftFields(proposed, { together: ["start", "end"] });
  const attendees = draft.attendees.split("\n").filter(Boolean);
  const edits: CalendarEdits = {
    ...(draft.title !== proposed.title ? { title: draft.title.trim() } : {}),
    ...(draft.start !== proposed.start || draft.end !== proposed.end
      ? { start: draft.start, end: draft.end }
      : {}),
    ...(draft.attendees !== proposed.attendees ? { attendees } : {}),
    ...(draft.location !== proposed.location ? { location: draft.location.trim() } : {}),
    ...(draft.description !== proposed.description ? { description: draft.description } : {}),
  };
  useReport({ edits, ready: !typing && !!draft.title.trim() }, report);
  const { start, end } = proposed;
  return (
    <div onKeyDown={sendsOnModEnter(onSend)}>
      <CalendarBody
        change={{ ...change, ...draft, attendees }}
        proposed={change}
        account={account}
        marked={marked}
        changing={{
          moved: draft.start !== start || draft.end !== end,
          set: (fields) => setDraft((now) => ({ ...now, ...fields })),
          putBack: () => setDraft((now) => ({ ...now, start, end })),
          setGuests: (guests) => setDraft((now) => ({ ...now, attendees: guests.join("\n") })),
          onTyping: setTyping,
        }}
      />
    </div>
  );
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
  return (
    <CalendarBody
      change={change}
      proposed={change}
      account={account}
      marked={revisedLabels(changed)}
      changing={null}
    />
  );
}

function CalendarBody({
  change,
  proposed,
  account,
  marked,
  changing,
}: {
  change: CalendarChange;
  /** As Atlas proposed it, under the user's own changes. */
  proposed: CalendarChange;
  account?: string | null | undefined;
  marked: readonly string[];
  changing: Changing | null;
}) {
  const before = change.before ?? undefined;
  // The invite's own zone, else the user's: never this computer's, which may be neither.
  const own = useRepZone();
  const zone = change.zone || own || "";
  const now = when(change.start, change.end, change.all_day, zone, change.other_zone);
  const then = before
    ? when(before.start, before.end, change.all_day, zone, change.other_zone)
    : undefined;
  const wasTitled = before?.title && before.title !== change.title ? before.title : "";
  // Past this many, the guests' own line draws its faces and opens the whole list.
  const crowd = proposed.attendees.length > ONE_BY_ONE;
  const slides = changing && !change.all_day && !Number.isNaN(Date.parse(change.start));
  const nowShown = slides ? <DayAndTime change={change} zone={zone} changing={changing} /> : now;
  const guests =
    changing && !crowd ? (
      <PeopleLine
        label="Guests"
        added="Add a guest"
        people={change.attendees}
        onChange={changing.setGuests}
        onTyping={changing.onTyping}
      />
    ) : (
      change.attendees.length > 0 && (
        <ManyGuests
          attendees={change.attendees}
          also={account ?? null}
          few={change.attendees.join(", ")}
        />
      )
    );
  const whenSaid =
    then && then !== now ? (
      <>
        <s className="text-ink-3">{then}</s> → {nowShown}
      </>
    ) : (
      nowShown
    );
  return (
    <div className="flex flex-col gap-2.5">
      {changesMeeting(change) && change.title + proposed.title && (
        <dl className="m-0 -mt-1 flex flex-wrap items-baseline gap-x-2 text-row leading-snug">
          <dt className="sr-only">Title</dt>{" "}
          <dd
            data-field="Title"
            className="m-0 min-w-0 flex-1 font-medium text-ink [overflow-wrap:anywhere]"
          >
            {changing ? (
              <TitleInput
                label="Title"
                value={change.title}
                changed={marked.includes("Title")}
                onChange={(title) => changing.set({ title })}
              />
            ) : (
              change.title
            )}
            {wasTitled && (
              <span className="block text-meta font-normal text-ink-3">was {wasTitled}</span>
            )}
          </dd>
        </dl>
      )}
      {/* On a wide card the day stands beside who and where; on a narrow one, over them. */}
      <div className="grid grid-cols-1 gap-x-8 gap-y-2.5 @min-[720px]/card:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] @min-[960px]/card:grid-cols-[minmax(0,520px)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-2.5">
          <div className="flex min-h-8 items-center gap-3">
            <Leaves change={change} zone={zone} />
            <dl className="m-0 min-w-0 flex-1 text-body leading-5 font-medium text-ink">
              <dt className="sr-only">When</dt>{" "}
              <dd data-field="When" className="m-0 [overflow-wrap:anywhere]">
                {marked.includes("When") ? <Changed>{whenSaid}</Changed> : whenSaid}
              </dd>
            </dl>
            {changing?.moved && (
              <Button
                size="icon-xs"
                variant="ghost"
                aria-label="Put the time back"
                title={`Back to ${when(proposed.start, proposed.end, false, zone)}`}
                onClick={changing.putBack}
              >
                <Icon name="undo" size="s" />
              </Button>
            )}
          </div>
          {((change.day ?? []).length > 0 || slides) && (
            <YourDay change={change} proposed={proposed} zone={zone} changing={changing} />
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-2.5 empty:hidden @min-[720px]/card:pt-1">
          {guests && (
            <div className="flex items-start gap-2">
              <dl className="m-0 min-w-0 flex-1 text-meta leading-6 text-ink-2">
                <dt className="sr-only">Guests</dt>{" "}
                <dd data-field="Guests" className="m-0 [overflow-wrap:anywhere]">
                  {marked.includes("Guests") ? <Changed>{guests}</Changed> : guests}
                </dd>
              </dl>
              {!crowd && !changing && (
                <FaceStack addresses={change.attendees} className="order-first" />
              )}
            </div>
          )}
          <Lines
            atFold={[
              "Taken off",
              "Call",
              ...(!before || before.location !== change.location || changing ? ["Where"] : []),
              "Notes",
            ]}
            marked={marked}
            lines={[
              ["Taken off", (change.removed ?? []).join(", ")],
              ["Call", change.conference ? "A call link is added" : ""],
              [
                "Where",
                changing && proposed.location ? (
                  <>
                    <LineInput
                      label="Where"
                      value={change.location}
                      placeholder="Nowhere yet"
                      onChange={(location) => changing.set({ location })}
                    />
                    {before?.location && before.location !== change.location
                      ? ` (was ${before.location})`
                      : null}
                  </>
                ) : (
                  was(change.location, before?.location)
                ),
              ],
              [
                "Notes",
                proposed.description &&
                  (changing && !change.notes_cut ? (
                    <WholeWords
                      words={change.description}
                      within={(shown) => (
                        <WordsLine
                          label="Notes"
                          words={change.description}
                          onChange={(description) => changing.set({ description })}
                        >
                          {shown}
                        </WordsLine>
                      )}
                    />
                  ) : (
                    <WholeWords words={change.description} />
                  )),
              ],
            ]}
          />
        </div>
      </div>
    </div>
  );
}

/** Its day, which opens a month, and its hours in the words the strip under it changes. */
function DayAndTime({
  change,
  zone,
  changing,
}: {
  change: CalendarChange;
  zone: string;
  changing: Changing;
}) {
  const from = new Date(change.start);
  const said = when(change.start, change.end, false, zone, change.other_zone);
  const day = onClock(from, zone).day;
  const key = dayKeyIn(from, zone);
  const pick = (next: string) => {
    const days = Math.round((Date.parse(next) - Date.parse(key)) / (24 * HOUR));
    if (!days) return;
    const start = daysOn(change.start, days, zone);
    const long = Date.parse(change.end) - Date.parse(change.start);
    changing.set({
      start: new Date(start).toISOString(),
      end: new Date(start + long).toISOString(),
    });
  };
  return (
    <>
      <DateField
        aria-label="Day"
        value={key}
        onChange={pick}
        className="-mx-1.5 inline-flex h-6 items-baseline rounded-[6px] bg-transparent px-1.5 align-baseline font-medium shadow-none transition-colors hover:bg-paper [&>svg]:hidden"
      />
      <span>{said.startsWith(day) ? said.slice(day.length) : `, ${said}`}</span>
    </>
  );
}

/** A day as `DayLeaf` prints it; null when the time can't be read. */
export function leafOf(
  start: string,
  zone: string,
  allDay = false,
): { day: string; over: string } | null {
  const at = new Date(start);
  if (Number.isNaN(at.getTime())) return null;
  const said = allDay
    ? at.toLocaleDateString("en-US", { ...DAY, timeZone: "UTC" })
    : onClock(at, zone).day;
  const [, month = "", day = ""] = /^\w+, (\w+) (\d+)$/.exec(said) ?? [];
  return day ? { day, over: month } : null;
}

/** Whether two times fall on one day, so where a meeting was can be drawn beside where it goes. */
function sameDay(one: string, other: string, zone: string): boolean {
  if (one === other) return false;
  const [from, to] = [leafOf(one, zone), leafOf(other, zone)];
  return !!from && from.day === to?.day && from.over === to.over;
}

/** The meeting's day, and the one it leaves when it moves to another. */
function Leaves({ change, zone }: { change: CalendarChange; zone: string }) {
  const to = leafOf(change.start, zone, change.all_day);
  const from = change.before ? leafOf(change.before.start, zone, change.all_day) : null;
  if (!to) return null;
  const moves = from && (from.day !== to.day || from.over !== to.over);
  return (
    <span aria-hidden="true" className="flex flex-none items-center gap-1.5 text-ink-3">
      {moves && (
        <>
          <span className="opacity-45">
            <DayLeaf {...from} />
          </span>
          <Icon name="right" size="xs" />
        </>
      )}
      <DayLeaf {...to} />
    </span>
  );
}

/** The user's other events on the day the meeting now stands on: the card's own while it stays on
 * the day Atlas proposed, else read from the calendar; null until they are known. */
function useDay(
  change: CalendarChange,
  proposed: CalendarChange,
  zone: string,
): readonly CalendarDayEvent[] | null {
  const from = dayStartIn(Date.parse(change.start), zone);
  const stays = dayKeyIn(from, zone) === dayKeyIn(Date.parse(proposed.start), zone);
  const read = useMeetings(from, dayEndIn(from, zone), !stays && !Number.isNaN(from)).data;
  if (stays) return change.day?.length ? change.day : null;
  if (!read) return null;
  const itself = change.before ? Date.parse(change.before.start) : null;
  return read.meetings
    .filter((each) => startOf(each, zone) !== itself)
    .map((each) => ({
      title: meetingName(each),
      start: new Date(startOf(each, zone)).toISOString(),
      end: new Date(endOf(each, zone)).toISOString(),
      all_day: isAllDay(each),
    }));
}

function YourDay({
  change,
  proposed,
  zone,
  changing,
}: {
  change: CalendarChange;
  proposed: CalendarChange;
  zone: string;
  changing: Changing | null;
}) {
  const [open, setOpen] = useState(false);
  const foldId = useId();
  const around = useDay(change, proposed, zone);
  const meeting = { ...change, all_day: change.all_day ?? false, mine: true };
  const day = [...(around ?? []).map((event) => ({ ...event, mine: false })), meeting].sort(
    (a, b) => new Date(a.start).getTime() - new Date(b.start).getTime(),
  );
  const clock = (moment: string) => onClock(new Date(moment), zone).clock;
  const over = meeting.all_day
    ? []
    : (around ?? []).filter(
        (event) =>
          !event.all_day &&
          Date.parse(event.start) < Date.parse(change.end) &&
          Date.parse(event.end) > Date.parse(change.start),
      );
  const slide = (slot: Slot) => {
    const now = slotIn(change.start, change.end, zone);
    if (!now || !changing) return;
    const start = Date.parse(change.start) + (slot.from - now.from) * HOUR;
    changing.set({
      start: new Date(start).toISOString(),
      end: new Date(start + (slot.to - slot.from) * HOUR).toISOString(),
    });
  };
  const leaves = changing?.moved ? proposed : change.before;
  return (
    <section className="flex flex-col gap-1.5">
      {!meeting.all_day && (
        <DayStrip
          events={day.filter((event) => !event.all_day)}
          left={leaves && sameDay(leaves.start, change.start, zone) ? leaves : null}
          zone={zone}
          onSlide={changing ? slide : undefined}
        />
      )}
      {around && (
        <>
          <div className="flex min-w-0 items-center gap-3 text-meta">
            <button
              type="button"
              aria-expanded={open}
              aria-controls={foldId}
              onClick={() => setOpen(!open)}
              className={cn(
                PRESS_ROOM,
                "flex w-fit flex-none items-center gap-1 text-ink-3 hover:text-ink-2",
              )}
            >
              Your day
              <Icon
                name="down"
                size="s"
                className={cn(
                  "flex-none transition-transform motion-reduce:transition-none",
                  open && "rotate-180",
                )}
              />
            </button>
            <span role="status" className="min-w-0 truncate font-medium text-ink">
              {over.length > 0 && `Over ${over.map((event) => event.title).join(" and ")}`}
            </span>
          </div>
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
        </>
      )}
    </section>
  );
}
