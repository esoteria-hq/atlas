// The ground a page stands on: the days behind and ahead of whoever it is about, with now a place
// of its own between them. Run the pointer along it and the day it is over says what passed; a
// press keeps that open. Bare ground pulls and throws. A press on a free day ahead sets a reminder
// for it, and a reminder already set is carried to another day.
import {
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
  useRef,
  useState,
} from "react";
import type { CalendarMeeting } from "../../api/meetings";
import type { PageOwed } from "../../api/rolodex-pages";
import { Icon, type IconName } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { dayOf, noonOf, type Zone } from "../../lib/day-clock";
import { clockIn, dayKeyIn, daysFrom, weekdayDateOf } from "../../lib/time";
import { useCarry } from "../../lib/use-carry";
import { useComesTo, useGround } from "../../lib/use-ground";
import { cn } from "../../lib/utils";
import { isAllDay, startOf } from "../calendar";
import {
  dayWords,
  type Line,
  lineOf,
  type Mark,
  type MarkKind,
  type PlacedMark,
  NAME_LEAST,
  NAME_MOST,
} from "./line-of-days";
import "./timeline.css";

const ICON: Record<MarkKind, IconName> = {
  email: "mail",
  meeting: "cal",
  call: "phone",
  message: "chat",
  reminder: "bell",
  close: "tag",
};
const lightOf = (mark: Mark) => lightOfIcon(ICON[mark.kind]);

type Styles = CSSProperties & Record<`--${string}`, string | number>;

const LANE_PX = 36;
/** From the ground's foot to its first lane: the ticks and the months. */
const FOOT_PX = 46;
const MARK_BOX = 28;
const CARD_PX = 332;
/** The frame before it is measured, and where nothing is. */
const VIEW = 1104;
/** Nearer a mark than this, a day ahead is the mark's; further, it is free. */
const FREE_PX = 20;

interface TimelineMoves {
  openMeeting: (m: CalendarMeeting) => void;
  openPage: (path: string) => void;
  /** Sets a reminder for a day (YYYY-MM-DD); null where none can be set. */
  remind: ((day: string) => void) | null;
  /** Carries the reminder to another day; false when it couldn't be. */
  moveReminder: (day: string) => Promise<boolean>;
  changeReminder: () => void;
  cancelReminder: () => void;
}

/** Where now stands in the frame. With nothing behind it, it stands at the page's own edge and the
 * line is what is ahead; on a page's one lane, what comes after the line shows at the frame's end.
 */
function frameOf(view: number, now: number, past: boolean, inLane: boolean) {
  const edge = Math.max(48, (view - 1120) / 2 + 48);
  const behind = !past
    ? edge
    : now < 10
      ? view * 0.62
      : view < 800
        ? Math.max(64, Math.min(view * 0.24, view - now - 60))
        : view * 0.34;
  const ahead = view - Math.round(behind) - now - (inLane ? 96 : 0);
  return { behind: Math.round(behind), now, ahead: Math.max(180, ahead) };
}

/** What the ground needs over its days: what waits at now, or the marks with one of them open. */
const CARD_ROOM = 128;
/** A tall window opens more of what passed, over the first, as far as there is room. */
const LEVELS_MOST = 4;
/** With this much to spare, the days stand lower, with the open sky of the page's head over
 * them. */
const ROOMY_PX = 420;
const AIRY_PX = 300;
const OTHER_PX = 268;
const heightOf = (lanes: number, marks: number, waits: number): number =>
  FOOT_PX + Math.max(waits + 12, lanes * LANE_PX + (marks > 0 ? CARD_ROOM : 24));

const clamp = (value: number, least: number, most: number) =>
  Math.max(least, Math.min(Math.max(least, most), value));

/** "12 days ago", "in 5 days": how far a time is from now. */
function farWords(at: number, now: number, zone: Zone): string | null {
  const days = daysFrom(at, now, zone);
  if (Math.abs(days) < 2) return null;
  return days < 0 ? `${-days} days ago` : `in ${days} days`;
}

export function Timeline({
  marks,
  now,
  zone,
  short,
  source,
  owedLit,
  text,
  follow,
  moves,
  size,
  tall = null,
  most = 0,
  children,
}: {
  marks: readonly Mark[];
  now: number;
  zone: string | undefined;
  short: string;
  /** The source note a link under the pointer goes to: the touch it came from lights. */
  source: string | null;
  /** What is owed, under the pointer where it waits: its day lights. */
  owedLit: PageOwed | null;
  /** A page's markdown with its links made ones the app follows. */
  text: (markdown: string) => string;
  follow: (href: string) => (() => void) | null;
  moves: TimelineMoves;
  /** What stands at now, in px. */
  size: { width: number; height: number };
  /** On a page's one lane, with what is known after it: the lane's own height. */
  tall?: number | null;
  /** As tall as it may be where the window has room to spare. */
  most?: number;
  /** What waits on the user, standing at now; null with nothing waiting. */
  children: ReactNode;
}) {
  const lane = useRef<HTMLDivElement>(null);
  const head = useRef<HTMLSpanElement>(null);
  const headWords = useRef<HTMLSpanElement>(null);
  const inLane = tall !== null;
  const past = marks.some((mark) => mark.at <= now);
  const [view, setView] = useState(VIEW);
  const frame = frameOf(view, size.width, past, inLane);
  const line = lineOf(marks, now, frame, zone);
  const { placed, lanes } = line;
  // Opened at now; from then on where it stands is the user's.
  const start = line.now.from - frame.behind;
  const ground = useGround(lane, { start, width: line.width, onView: setView, outer: inLane });
  /** How far along the frame stood as the last mark was reached for. */
  const [seen, setSeen] = useState<number | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [near, setNear] = useState<string | null>(null);
  const [free, setFree] = useState<number | null>(null);
  const {
    ref: rows,
    onKeyDown,
    onFocus,
  } = useRovingList<HTMLDivElement>({ columns: true, inPageOrder: true });
  const by = (key: string | null) => placed.find(({ mark }) => mark.key === key) ?? null;
  const said = placed.filter(({ mark }) => !!mark.words);
  // The newest thing that passed is open at rest, or else the nearest there is, where there is room
  // for it beside now.
  const newest =
    said.at(-1) ??
    placed.filter(({ mark }) => mark.at <= now).at(-1) ??
    placed.find(({ mark }) => mark.at > now) ??
    null;
  const side = newest && newest.mark.at > now ? frame.ahead : frame.behind;
  const rest = side >= CARD_PX ? newest : null;
  const pinned = by(picked) ?? rest;
  const carry = useCarry();
  const reminder = placed.find(({ mark }) => mark.kind === "reminder") ?? null;
  const dayAt = (x: number) => dayKeyIn(line.timeAt(Math.max(line.now.to, x)), zone);
  // A reminder in the hand is on the day under it, on its mark and on its card alike.
  const held: PlacedMark | null =
    reminder && carry.by !== null
      ? {
          ...reminder,
          x: reminder.x + carry.by,
          mark: {
            ...reminder.mark,
            at: noonOf(dayAt(reminder.x + carry.by), zone),
          },
        }
      : null;
  const open = held ?? by(near) ?? pinned;

  const least = heightOf(lanes, placed.length, size.height);
  const levels = inLane ? 1 : clamp(1 + Math.floor((most - least) / CARD_ROOM), 1, LEVELS_MOST);
  // With room to spare, what comes next stands open too, on its own side of now.
  const next = placed
    .filter(({ mark }) => mark.at > now)
    .find((one) => one !== rest && one.x < start + view);
  const others = [
    ...(levels > 1 && rest ? othersOf(said, rest, line, levels, start) : []),
    ...(levels > 1 && next && frame.ahead > OTHER_PX + 32 ? [{ one: next, level: 0 }] : []),
  ];
  const height = Math.max(
    least + Math.max(0, ...others.map((one) => one.level)) * CARD_ROOM,
    most >= ROOMY_PX ? AIRY_PX : 0,
  );
  const isOther = (key: string | null) => others.some(({ one }) => one.mark.key === key);
  // A touch that has a card of its own already is only pointed out.
  const shown = held || !isOther(open?.mark.key ?? null) ? open : rest;

  const linked = source ? placed.filter(({ mark }) => mark.sources?.includes(source)) : [];
  const due = owedLit?.due ? xOfDay(line, owedLit.due, zone) : null;
  useComesTo(lane, linked[0]?.x ?? due ?? undefined, ground.glide);

  const day = (mark: Mark) => dayWords(dayKeyIn(mark.at, zone), now, zone);
  const hideHead = () => {
    lane.current?.removeAttribute("data-scrubbing");
    setFree(null);
  };
  /** Where the pointer is on the line, when it is over the days rather than what stands on them. */
  const place = (event: PointerEvent<HTMLDivElement> | MouseEvent<HTMLDivElement>) => {
    const target = event.target;
    if (!(target instanceof Element) || target.closest("[data-stands]")) return null;
    const box = event.currentTarget.getBoundingClientRect();
    const drawn = event.currentTarget.firstElementChild?.getBoundingClientRect() ?? box;
    const x = event.clientX - drawn.left;
    const up = box.bottom - event.clientY;
    if (up > FOOT_PX + lanes * LANE_PX + 8) return null;
    if (x > line.now.from - 2 && x < line.now.to + 2) return null;
    return { x, up };
  };
  const over = (event: PointerEvent<HTMLDivElement>) => {
    if (held || event.currentTarget.hasAttribute("data-pulling")) return hideHead();
    const found = place(event);
    if (!found) return hideHead();
    const { x, up } = found;
    const ahead = x > line.now.to;
    let best: { off: number; one: PlacedMark } | null = null;
    for (const one of placed) {
      if (one.x > line.now.to !== ahead) continue;
      const rise = FOOT_PX + one.lane * LANE_PX + MARK_BOX / 2;
      const off = Math.abs(one.x - x) + Math.abs(rise - up) * 0.5;
      if (!best || off < best.off) best = { off, one };
    }
    const mine = !!best && (!ahead || Math.abs(best.one.x - x) < FREE_PX || !moves.remind);
    setNear(mine && best ? best.one.mark.key : null);
    setSeen(ground.seen());
    const when = line.timeAt(x);
    setFree(mine || !ahead ? null : when);
    event.currentTarget.toggleAttribute("data-scrubbing", true);
    head.current?.style.setProperty("transform", `translateX(${x}px)`);
    if (headWords.current) {
      const far = farWords(when, now, zone);
      const words = weekdayDateOf(dayOf(when, zone));
      headWords.current.textContent =
        !mine && ahead ? `Remind me ${words}` : `${words}${far ? `, ${far}` : ""}`;
      const across = x - ground.seen();
      // Leans with its place, so it stays on the ground at either end.
      headWords.current.style.setProperty("--lean", `${-(across / view) * 100}%`);
    }
  };
  const styles: Styles = { "--lanes": lanes };
  const freeDay = free === null ? null : dayKeyIn(free, zone);

  return (
    <section
      aria-label={`Timeline with ${short}`}
      data-walk-stop={inLane ? "Timeline" : undefined}
      className="timeline-room"
      data-in-lane={inLane || undefined}
      style={{
        // On one lane it is as tall as what waits at now, which takes all there is.
        height: tall === null ? height : size.height > 0 ? tall : Math.min(tall, least),
        width: inLane ? Math.round(line.width) : undefined,
      }}
    >
      <div
        ref={lane}
        className="timeline"
        data-moves={(!inLane && line.width > view + 1) || undefined}
        data-held={held ? "" : undefined}
        data-free={freeDay ?? undefined}
        style={styles}
        onPointerMove={over}
        onPointerLeave={() => {
          hideHead();
          setNear(null);
        }}
        onClick={(event) => {
          if (ground.pulled() || !moves.remind || !freeDay || !place(event)) return;
          if (event.target instanceof Element && event.target.closest("button")) return;
          moves.remind(freeDay);
        }}
      >
        <div
          ref={rows}
          onKeyDown={(event: KeyboardEvent<HTMLDivElement>) => {
            if (event.key === "Escape" && picked !== null) {
              event.preventDefault();
              setPicked(null);
              setNear(null);
              return;
            }
            onKeyDown(event);
          }}
          onFocus={onFocus}
          className="timeline-line"
          style={{ width: Math.round(line.width) }}
        >
          <Days line={line} />
          <span aria-hidden="true" ref={head} className="timeline-head">
            <span ref={headWords} />
          </span>
          {freeDay && free !== null && (
            <span
              aria-hidden="true"
              data-light="dawn"
              className="timeline-free"
              style={{ left: xOfDay(line, freeDay, zone), bottom: FOOT_PX }}
            >
              <i>
                <Icon name="bell" size="s" />
              </i>
            </span>
          )}
          {owedLit && due !== null && (
            <span
              aria-hidden="true"
              data-light={owedLit.who === "user" ? "amber" : undefined}
              className="timeline-due"
              style={{ left: due, bottom: 6 }}
            >
              {dayWords(owedLit.due ?? "", now, zone)}
            </span>
          )}
          <div
            className="timeline-now"
            data-stands=""
            data-walk-item={inLane && children !== null ? "amber" : undefined}
            data-walk-name={inLane && children !== null ? "Today" : undefined}
            data-waits={children !== null || undefined}
            style={{ left: line.now.from, width: line.now.to - line.now.from }}
          >
            {children}
            <b aria-hidden="true">Today</b>
          </div>
          {placed.map(({ mark, x, lane: up }) => (
            <i
              key={mark.key}
              aria-hidden="true"
              className="timeline-stem"
              style={{ left: x, height: FOOT_PX + up * LANE_PX - 38 }}
            />
          ))}
          {placed.map((one) => (
            <MarkKey
              key={one.mark.key}
              one={one}
              zone={zone}
              held={held && one === reminder ? held : null}
              label={`${day(one.mark)}: ${one.mark.title}`}
              ahead={one.mark.at > now}
              named={inLane}
              carded={isOther(one.mark.key)}
              open={one === open || (!!held && one === reminder)}
              pressed={one === pinned}
              lit={linked.includes(one)}
              onNear={(key) => {
                setNear(key);
                if (!key) return;
                const stands = ground.seen();
                const across = one.x - stands;
                const inView = across > 60 && across < view - 60;
                const to = inView ? stands : Math.max(0, one.x - view / 2);
                setSeen(to);
                if (!inView) ground.glide(to);
              }}
              onPress={() => {
                if (!ground.pulled() && !carry.carried()) setPicked(one.mark.key);
              }}
              onTake={
                one === reminder
                  ? (event) =>
                      carry.take(event, {
                        least: line.now.to + 16 - one.x,
                        drop: async (by) => {
                          const to = dayAt(one.x + by);
                          if (to !== dayAt(one.x)) await moves.moveReminder(to);
                        },
                      })
                  : null
              }
            />
          ))}
          {others.map(({ one, level }) => (
            <Card
              key={one.mark.key}
              one={one}
              line={line}
              seen={start}
              view={view}
              day={day(one.mark)}
              now={now}
              zone={zone}
              text={text}
              follow={follow}
              moves={moves}
              level={level}
              wide={OTHER_PX}
              lit={one === open}
            />
          ))}
          {shown && (
            <Card
              one={shown}
              line={line}
              seen={shown === rest ? start : (seen ?? start)}
              view={view}
              day={day(shown.mark)}
              now={now}
              zone={zone}
              text={text}
              follow={follow}
              moves={moves}
            />
          )}
        </div>
      </div>
    </section>
  );
}

const xOfDay = (line: Line, day: string, zone: Zone): number => {
  const noon = noonOf(day, zone);
  // The line reads a place as a time; the day's own place is the tick nearest its noon.
  let best = line.now.to;
  let off = Number.POSITIVE_INFINITY;
  for (const tick of line.days) {
    const apart = Math.abs(line.timeAt(tick.x) - noon);
    if (tick.x > line.now.to && apart < off) [best, off] = [tick.x, apart];
  }
  return best;
};

/** The days themselves: a tick each, the months' names, and the long quiets between. */
function Days({ line }: { line: Line }) {
  const drawn = (mondays: boolean) =>
    line.days
      .filter((one) => one.monday === mondays)
      .map((one) => `M${one.x.toFixed(1)} 0v${mondays ? 9 : 5}`)
      .join("");
  return (
    <span aria-hidden="true" className="timeline-days">
      <svg width={Math.round(line.width)} height="9">
        <path d={drawn(false)} />
        <path d={drawn(true)} data-monday="" />
      </svg>
      {line.months.map(({ label, x }) => (
        <span key={x} className="timeline-month" style={{ left: x }}>
          {label}
        </span>
      ))}
      {line.quiet.map(({ x, width, words }) => (
        <span key={x} className="timeline-quiet" style={{ left: x, width }}>
          <span>{words}</span>
        </span>
      ))}
    </span>
  );
}

function MarkKey({
  one,
  held,
  zone,
  label,
  ahead,
  open,
  pressed,
  lit,
  onNear,
  onPress,
  onTake,
  named,
  carded,
}: {
  one: PlacedMark;
  /** Where it is while the hand has it. */
  held: PlacedMark | null;
  zone: Zone;
  label: string;
  ahead: boolean;
  open: boolean;
  pressed: boolean;
  lit: boolean;
  onNear: (key: string | null) => void;
  onPress: () => void;
  /** Takes it in the hand, to carry it to another day. */
  onTake: ((event: PointerEvent<HTMLButtonElement>) => void) | null;
  /** On a page's one lane, its rule marks this too, by its name. */
  named: boolean;
  /** Its card stands open and says what it is. */
  carded: boolean;
}) {
  const { mark, x, lane, room, side } = one;
  return (
    <button
      type="button"
      data-raw="tile"
      {...ROVING_ROW}
      onPointerDown={onTake ?? undefined}
      data-walk-item={named ? (lightOf(mark) ?? "") : undefined}
      data-walk-name={named ? mark.title : undefined}
      data-carry={onTake ? "" : undefined}
      data-carried={held ? "" : undefined}
      data-light={lightOf(mark)}
      aria-label={label}
      aria-pressed={pressed}
      onFocus={(event) => {
        if (event.currentTarget.matches(":focus-visible")) onNear(mark.key);
      }}
      onBlur={() => onNear(null)}
      onClick={onPress}
      className={cn("timeline-mark", open && "open", ahead && "ahead", lit && "lit")}
      style={{ left: held?.x ?? x, bottom: FOOT_PX + lane * LANE_PX }}
    >
      <Icon name={ICON[mark.kind]} size="s" solid />
      {room > NAME_LEAST && !carded && (
        <span
          aria-hidden="true"
          data-side={side}
          style={{ maxWidth: Math.min(NAME_MOST, room - 10) }}
        >
          {mark.title}
        </span>
      )}
      {held && <em aria-hidden="true">{weekdayDateOf(dayOf(held.mark.at, zone))}</em>}
    </button>
  );
}

/** Where a mark's card stands: over the mark, in the frame, and on its own side of now, never over
 * what waits there, where there is the room. */
function cardLeft(
  x: number,
  { now: { from, to } }: Line,
  { seen, view }: { seen: number; view: number },
  width: number,
): number {
  if (x < seen || x > seen + view) return x - 28;
  let least = seen + 16;
  let most = seen + view - 16 - width;
  if (x < from && from - 14 - width >= least) most = Math.min(most, from - 14 - width);
  if (x > to && to + 14 <= most) least = Math.max(least, to + 14);
  return clamp(x - 28, least, most);
}

/** What else passed that has room to stand open beside the newest or over it, the newest first. */
function othersOf(
  said: readonly PlacedMark[],
  rest: PlacedMark,
  line: Line,
  levels: number,
  start: number,
): { one: PlacedMark; level: number }[] {
  const end = line.now.from - 14;
  const first = Math.max(start + 16, Math.min(rest.x - 28, end - CARD_PX));
  const taken: { from: number; to: number }[][] = [[{ from: first, to: first + CARD_PX }]];
  const found: { one: PlacedMark; level: number }[] = [];
  for (const one of [...said].reverse()) {
    if (one === rest || one.x > line.now.from || one.x < start + 16) continue;
    const from = Math.max(start + 16, Math.min(one.x - 28, end - OTHER_PX));
    const to = from + OTHER_PX;
    for (let level = 0; level < levels; level++) {
      const here = (taken[level] ??= []);
      if (here.some((other) => from < other.to + 12 && to > other.from - 12)) continue;
      here.push({ from, to });
      found.push({ one, level });
      break;
    }
  }
  return found;
}

/** What a mark is about, open where it stands. One card, which goes along the ground to the
 * next. */
function Card({
  one,
  line,
  seen,
  view,
  day,
  now,
  zone,
  text,
  follow,
  moves,
  level = 0,
  wide = CARD_PX,
  lit = false,
}: {
  one: PlacedMark;
  line: Line;
  /** How far along the frame stands, and how wide it is. */
  seen: number;
  view: number;
  day: string;
  now: number;
  zone: string | undefined;
  text: (markdown: string) => string;
  follow: (href: string) => (() => void) | null;
  moves: TimelineMoves;
  /** How many cards up from the days it stands, and how wide it may be. */
  level?: number;
  wide?: number;
  /** Its mark is under the hand. */
  lit?: boolean;
}) {
  const { mark, x } = one;
  const { lanes } = line;
  const width = Math.min(wide, view - 32);
  const stands = cardLeft(x, line, { seen, view }, width);
  const styles: Styles = {
    left: stands,
    width,
    "--mark": `${x - stands}px`,
    "--drop": `${(lanes - one.lane) * LANE_PX - MARK_BOX + 8 + level * CARD_ROOM}px`,
    "--level": level,
  };
  return (
    <div
      data-stands=""
      data-other={wide === CARD_PX ? undefined : ""}
      data-lit={lit || undefined}
      className="timeline-card"
      style={styles}
    >
      <div key={mark.key} className="leaf timeline-card-in">
        <CardWords
          mark={mark}
          day={day}
          now={now}
          zone={zone}
          text={text}
          follow={follow}
          moves={moves}
        />
      </div>
    </div>
  );
}

function CardWords({
  mark,
  day,
  now,
  zone,
  text,
  follow,
  moves,
}: {
  mark: Mark;
  day: string;
  now: number;
  zone: string | undefined;
  text: (markdown: string) => string;
  follow: (href: string) => (() => void) | null;
  moves: TimelineMoves;
}) {
  const { meeting, deal } = mark;
  const far = farWords(mark.at, now, zone);
  const when = [
    day,
    meeting && !isAllDay(meeting) ? clockIn(startOf(meeting, zone), zone) : null,
    far,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <>
      <span className="text-faint text-ink-3">{when}</span>
      <div data-content="" className="timeline-words text-body text-ink">
        {(meeting || deal || !mark.words) && <p className="m-0 font-medium">{mark.title}</p>}
        {mark.words && <Markdown text={text(mark.words)} variant="document" follow={follow} />}
      </div>
      {meeting && (
        <Acts>
          <Button size="sm" variant="quiet" onClick={() => moves.openMeeting(meeting)}>
            Open the meeting
          </Button>
        </Acts>
      )}
      {deal?.page && (
        <Acts>
          <Button size="sm" variant="quiet" onClick={() => deal.page && moves.openPage(deal.page)}>
            Open the deal
          </Button>
        </Acts>
      )}
      {mark.kind === "reminder" && (
        <Acts>
          <Button size="sm" variant="quiet" onClick={moves.changeReminder}>
            Change the day
          </Button>
          <Button size="sm" variant="ghost" onClick={moves.cancelReminder}>
            Cancel the reminder
          </Button>
        </Acts>
      )}
    </>
  );
}

const Acts = ({ children }: { children: ReactNode }) => (
  <div className="flex flex-none items-center gap-1.5 pt-1">{children}</div>
);
