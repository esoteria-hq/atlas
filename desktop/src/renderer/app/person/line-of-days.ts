// Everything the app knows happened with someone, or will, laid along one line of days: touches,
// meetings, a reminder, a deal's close. What is owed waits at now, never here too. Now is a place
// on it with a width of its own: what has been ends at its left, and what is ahead starts at its
// right.
import type { PageDeal, RolodexPage } from "../../api/rolodex-pages";
import type { CalendarMeeting } from "../../api/meetings";
import type { PersonReminder } from "../../api/person";
import { isAllDay, meetingName, startOf } from "../calendar";
import { dayOf, dayStart, instantOf, noonOf, type Zone } from "../../lib/day-clock";
import { dayKeyIn } from "../../lib/time";
import { dayOf as touchDay } from "../rolodex";
import { placeOfLink } from "./page-links";
import { plainWords, touchLines } from "./touches";

export type MarkKind = "email" | "meeting" | "call" | "message" | "reminder" | "close";

export interface Mark {
  key: string;
  kind: MarkKind;
  /** Noon, on the user's clock, for a thing with only a day, so it stands in the middle of it. */
  at: number;
  /** What it is, in a few plain words. */
  title: string;
  /** What passed, as the page's markdown says it. */
  words?: string;
  /** Opens this meeting rather than its own words. */
  meeting?: CalendarMeeting;
  /** The deal that closes. */
  deal?: Pick<PageDeal, "name" | "close" | "page">;
  /** The source notes its words cite (`placeOfLink`'s paths). */
  sources?: readonly string[];
}

const DAY_MS = 86_400_000;

const LINK = /\]\(<?([^)>\s]+)>?\)/g;
/** The source notes some of a page's markdown links to. */
const sourcesIn = (markdown: string): string[] =>
  [...markdown.matchAll(LINK)].flatMap(([, href]) => {
    const place = placeOfLink(href ?? "");
    return place && "source" in place ? [place.source] : [];
  });

export function marksOf({
  sections,
  meetings,
  deals,
  reminder,
  now,
  zone,
}: {
  sections: RolodexPage["sections"];
  meetings: readonly CalendarMeeting[];
  deals: readonly Pick<PageDeal, "name" | "close" | "page">[];
  reminder: Pick<PersonReminder, "id" | "day" | "what"> | null;
  now: number;
  zone?: Zone;
}): Mark[] {
  const marks: Mark[] = meetings.map((m) => ({
    key: `meeting:${m.id}`,
    kind: "meeting",
    at: isAllDay(m) ? startOf(m, zone) + DAY_MS / 2 : startOf(m, zone),
    title: meetingName(m),
    meeting: m,
  }));
  const metOn = new Map(marks.map((mark) => [dayKeyIn(mark.at, zone), mark]));
  for (const [i, touch] of touchLines(sections).entries()) {
    // The page's line about a call the calendar holds says what came of it: one mark, not two.
    const met = touch.kind === "meeting" ? metOn.get(touch.day) : undefined;
    const sources = sourcesIn(touch.words);
    if (met && !met.words) Object.assign(met, { words: touch.words, sources });
    else
      marks.push({
        key: `touch:${touch.day}:${i}`,
        kind: touch.kind ?? "message",
        // One from today has passed by now, whatever the hour.
        at:
          touch.day === dayKeyIn(now, zone)
            ? Math.min(now, noonOf(touch.day, zone))
            : noonOf(touch.day, zone),
        sources,
        title: plainWords(touch.words),
        words: touch.words,
      });
  }
  for (const deal of deals)
    if (deal.close)
      marks.push({
        key: `close:${deal.name}`,
        kind: "close",
        at: noonOf(deal.close, zone),
        title: `${deal.name} closes`,
        deal,
      });
  if (reminder)
    marks.push({
      key: `reminder:${reminder.id}`,
      kind: "reminder",
      at: noonOf(reminder.day, zone),
      title: reminder.what,
    });
  return marks.filter((mark) => Number.isFinite(mark.at)).sort((a, b) => a.at - b.at);
}

/** A day in words, its year said only where the day is far enough off to be mistaken. */
export function dayWords(day: string, now: number, zone: string | undefined): string {
  const words = touchDay(day, now, zone);
  return Math.abs(noonOf(day, zone) - now) < 180 * DAY_MS ? words.replace(/ \d{4}$/, "") : words;
}

export interface PlacedMark {
  mark: Mark;
  /** How far along the line, in px. */
  x: number;
  lane: number;
  /** Clear space beside it in its lane, in px, for its name, and the side it is on. */
  room: number;
  side: "after" | "before";
}

/** A long stretch with nothing in it, drawn short and said in words. */
interface Quiet {
  x: number;
  width: number;
  words: string;
}

export interface Line {
  /** In px, now's own width included. */
  width: number;
  /** Where now's place starts and ends. */
  now: { from: number; to: number };
  placed: PlacedMark[];
  lanes: number;
  /** A tick a day, a taller one on a Monday; none where a quiet stretch is folded. */
  days: { x: number; monday: boolean }[];
  months: { label: string; x: number }[];
  quiet: Quiet[];
  /** The time a place on the line stands for. */
  timeAt: (x: number) => number;
}

/** How wide a day may be: the first that keeps marks clear of each other. */
const DAY_PX = [9, 13, 18, 25, 34];
const MARK_PX = 34;
const LANES_MOST = 3;
/** A name with less room than this isn't said at rest. */
export const NAME_LEAST = 84;
export const NAME_MOST = 210;
/** Clear ground either side of now's place. */
const BESIDE_PX = 30;
/** Never less than this either side of today, so one mark isn't a line of its own. */
const BEHIND = 28 * DAY_MS;
const NOTHING_BEHIND = 3 * DAY_MS;
const AHEAD = 18 * DAY_MS;
/** More days than this with nothing in them are drawn as wide as this many. */
const QUIET_DAYS = 45;
const MONTH_LEAST = 44;

type Knot = readonly [at: number, x: number];

/** One side of now: how wide it is, and where each time on it stands from its start. */
function sideOf(from: number, to: number, times: readonly number[], room: number, dayPx: number) {
  const stops = [from, ...times, to].sort((a, b) => a - b);
  const knots: Knot[] = [[from, 0]];
  const folds: { from: number; to: number }[] = [];
  let x = 0;
  for (const [i, stop] of stops.entries()) {
    const before = stops[i - 1];
    if (before === undefined || stop === before) continue;
    const days = (stop - before) / DAY_MS;
    x += Math.min(days, QUIET_DAYS) * dayPx;
    if (days > QUIET_DAYS) folds.push({ from: before, to: stop });
    knots.push([stop, x]);
  }
  const stretch = Math.max(1, room / Math.max(1, x));
  return {
    width: x * stretch,
    knots: knots.map(([t, at]): Knot => [t, at * stretch]),
    folds,
  };
}

function between(knots: readonly Knot[], value: number, by: 0 | 1): number {
  const to = by === 0 ? 1 : 0;
  const next = knots.findIndex((knot) => knot[by] >= value);
  const b = knots[Math.max(1, next === -1 ? knots.length - 1 : next)];
  const a = knots[Math.max(0, next === -1 ? knots.length - 2 : next - 1)];
  if (!a || !b || b[by] === a[by]) return (a ?? b)?.[to] ?? 0;
  const part = Math.max(0, Math.min(1, (value - a[by]) / (b[by] - a[by])));
  return a[to] + (b[to] - a[to]) * part;
}

function inLanes(marks: readonly Mark[], xOf: (t: number) => number, end: number) {
  const ends: number[] = [];
  let clear = true;
  const placed: PlacedMark[] = marks.map((mark) => {
    const x = xOf(mark.at);
    let lane = ends.findIndex((last) => x - last >= MARK_PX);
    if (lane === -1) {
      lane = ends.length < LANES_MOST ? ends.length : ends.indexOf(Math.min(...ends));
      if (ends.length >= LANES_MOST) clear = false;
    }
    ends[lane] = x;
    return { mark, x, lane, room: 0, side: "after" };
  });
  for (const [i, one] of placed.entries()) {
    const next = placed.slice(i + 1).find((other) => other.lane === one.lane);
    const was = placed
      .slice(0, i)
      .filter((other) => other.lane === one.lane)
      .at(-1);
    const after = (next?.x ?? end) - one.x - MARK_PX;
    // One whose name wouldn't fit after it has it before, where the last one's leaves room.
    const named =
      was?.side === "after" && was.room >= NAME_LEAST ? Math.min(was.room, NAME_MOST) : 0;
    const before = one.x - (was ? was.x + MARK_PX + named : 0) - MARK_PX;
    one.side = after < NAME_LEAST && before > after ? "before" : "after";
    one.room = one.side === "after" ? after : before;
  }
  return { placed, clear };
}

function quietWords(from: number, to: number): string {
  const days = Math.round((to - from) / DAY_MS);
  const months = Math.round(days / 30.4);
  if (months < 24) return `${Math.max(2, months)} quiet months`;
  return `${Math.round(months / 12)} quiet years`;
}

/** The line, in a frame `view` px wide where now's place is `now` px and starts `ahead` of the
 * frame's end, so what has been and what comes both fill it. */
export function lineOf(
  marks: readonly Mark[],
  now: number,
  frame: { behind: number; now: number; ahead: number },
  zone?: Zone,
): Line {
  const been = marks.filter((mark) => mark.at <= now);
  const coming = marks.filter((mark) => mark.at > now);
  const from = Math.min(
    now - (been.length > 0 ? BEHIND : NOTHING_BEHIND),
    ...been.map((mark) => mark.at - 3 * DAY_MS),
  );
  const to = Math.max(now + AHEAD, ...coming.map((mark) => mark.at + 5 * DAY_MS));
  const lay = (dayPx: number) => {
    const past = sideOf(
      from,
      now,
      been.map((mark) => mark.at),
      frame.behind - BESIDE_PX,
      dayPx,
    );
    const next = sideOf(
      now,
      to,
      coming.map((mark) => mark.at),
      frame.ahead - BESIDE_PX,
      dayPx,
    );
    const nowFrom = past.width + BESIDE_PX;
    const nowTo = nowFrom + frame.now;
    const xOf = (t: number) =>
      t <= now ? between(past.knots, t, 0) : nowTo + BESIDE_PX + between(next.knots, t, 0);
    const width = nowTo + BESIDE_PX + next.width;
    const a = inLanes(been, xOf, nowFrom);
    const b = inLanes(coming, xOf, width);
    return { past, next, nowFrom, nowTo, xOf, width, a, b, clear: a.clear && b.clear };
  };
  const [first = 9, ...wider] = DAY_PX;
  let laid = lay(first);
  for (const dayPx of wider) if (!laid.clear) laid = lay(dayPx);
  const { past, next, nowFrom, nowTo, xOf, width } = laid;
  const placed = [...laid.a.placed, ...laid.b.placed];

  const folds = [...past.folds, ...next.folds];
  const days: Line["days"] = [];
  const day = dayOf(from, zone);
  for (; ; day.setDate(day.getDate() + 1)) {
    const t = instantOf(day, 12 * 60, zone);
    if (t >= to) break;
    if (folds.some((fold) => t > fold.from + 3 * DAY_MS && t < fold.to - 3 * DAY_MS)) continue;
    days.push({ x: xOf(t), monday: day.getDay() === 1 });
  }
  const months: Line["months"] = [];
  const start = dayOf(from, zone);
  for (
    let month = new Date(start.getFullYear(), start.getMonth(), 1);
    dayStart(month, zone) < to;
    month = new Date(month.getFullYear(), month.getMonth() + 1, 1)
  ) {
    const x = Math.max(0, xOf(dayStart(month, zone)));
    const last = months.at(-1);
    const label = month.toLocaleDateString("en-US", {
      month: "short",
      ...(month.getMonth() === 0 && dayStart(month, zone) < now
        ? { year: "numeric" as const }
        : {}),
    });
    // Two too close: the later one, which more of what is in view belongs to.
    if (last && x - last.x < MONTH_LEAST) months.pop();
    const folded = folds.some((fold) => {
      const next = dayStart(new Date(month.getFullYear(), month.getMonth() + 1, 1), zone);
      return dayStart(month, zone) > fold.from && next < fold.to;
    });
    if (!folded && Math.abs(x - nowFrom) > BESIDE_PX) months.push({ label, x });
  }
  return {
    width,
    now: { from: nowFrom, to: nowTo },
    placed,
    lanes: Math.max(1, ...placed.map((one) => one.lane + 1)),
    days,
    months,
    quiet: folds.map((fold) => {
      const x = xOf(fold.from);
      return { x, width: xOf(fold.to) - x, words: quietWords(fold.from, fold.to) };
    }),
    timeAt: (x) =>
      x <= nowFrom
        ? between(past.knots, x, 1)
        : x < nowTo + BESIDE_PX
          ? now
          : between(next.knots, x - nowTo - BESIDE_PX, 1),
  };
}
