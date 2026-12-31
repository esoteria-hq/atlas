// The month in one line, over the lane it steers: every day with its meetings where they fall on
// it, and a frame round the hours in view that goes along as the lane does. A press goes to a day,
// a pull runs through them, and the arrows move by day and by week.
import {
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type PointerEvent,
  type RefObject,
  useRef,
} from "react";
import type { CalendarMeeting } from "../../api/meetings";
import { cn } from "../../lib/utils";
import {
  daysFrom,
  isAllDay,
  isOver,
  meetingName,
  monthName,
  onDay,
  timeOf,
} from "./calendar-words";
import { showFocus } from "../../lib/keyboard-focus";
import { nextFrame } from "../../lib/timers";
import { untilLetGo } from "../../lib/until-let-go";
import type { Zone } from "../../lib/day-clock";
import type { DayPlan } from "./day-lane";

export function DayStrip({
  y,
  mo,
  chosen,
  plans,
  meetings,
  state,
  now,
  zone,
  strip,
  scrub,
  mark,
  onPick,
  onMove,
}: {
  y: number;
  mo: number;
  chosen: number;
  /** The days as the lane has them, the month's own from the second to the last but one. */
  plans: readonly DayPlan[];
  meetings: readonly CalendarMeeting[];
  state: "reading" | "failed" | "ready";
  now: number;
  zone: Zone;
  strip: RefObject<HTMLDivElement | null>;
  /** Brings a place, in days and parts of a day from the lane's first, to the lane's middle. */
  scrub: (days: number) => void;
  mark: () => () => void;
  onPick: (day: number) => void;
  onMove: (to: Date) => void;
}) {
  const days = plans.slice(1, -1);
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = event.target instanceof HTMLElement ? event.target.dataset.d : undefined;
    if (event.metaKey || event.ctrlKey || event.altKey || !at) return;
    const to = moveTo(new Date(y, mo, Number(at)), event.key);
    if (!to) return;
    event.preventDefault();
    onMove(to);
    nextFrame(() => {
      const day = strip.current?.querySelector(`[data-d="${to.getDate()}"]`);
      if (day instanceof HTMLElement) showFocus(day);
    });
  };
  const pulled = usePull(strip, days.length, scrub, mark);
  const style: CSSProperties & Record<`--${string}`, number> = {
    "--days": days.length,
    "--at": chosen - 1,
  };
  return (
    <div className="day-strip-view">
      <div
        ref={strip}
        className="day-strip"
        role="group"
        aria-label={`${monthName(y, mo)} ${y}. Arrows move by day and week`}
        style={style}
        onKeyDown={onKey}
        {...pulled}
      >
        <span aria-hidden="true" className="strip-chosen" />
        {days.map((plan) => {
          const day = plan.date.getDate();
          return (
            <DayCell
              key={day}
              plan={plan}
              now={now}
              zone={zone}
              chosen={day === chosen}
              meetings={onDay(meetings, y, mo, day, zone)}
              state={state}
              onPick={() => onPick(day)}
            />
          );
        })}
        <span aria-hidden="true" className="strip-view" />
      </div>
    </div>
  );
}

/** Farther than this and a press is a pull along the days, not a pick. */
const PULL_PX = 6;

function usePull(
  strip: RefObject<HTMLDivElement | null>,
  days: number,
  scrub: (days: number) => void,
  mark: () => () => void,
) {
  /** The press that ends a pull picks nothing. */
  const pulled = useRef(false);
  return {
    onPointerDown: (event: PointerEvent) => {
      pulled.current = false;
      if (event.button !== 0 || event.pointerType === "touch") return;
      const from = event.clientX;
      const back = mark();
      untilLetGo({
        move: ({ clientX }) => {
          const box = strip.current?.getBoundingClientRect();
          if (!box || (!pulled.current && Math.abs(clientX - from) < PULL_PX)) return;
          pulled.current = true;
          const across = (clientX - box.left) / box.width;
          scrub(1 + Math.min(days - 0.01, Math.max(0, across * days)));
        },
        drop: () => undefined,
        back: () => {
          if (pulled.current) back();
          pulled.current = true;
        },
      });
    },
    onClickCapture: (event: MouseEvent) => {
      if (pulled.current && event.detail > 0) event.stopPropagation();
      pulled.current = false;
    },
  };
}

function moveTo(from: Date, key: string): Date | null {
  const weekday = (from.getDay() + 6) % 7;
  const by: Record<string, number> = {
    ArrowLeft: -1,
    ArrowRight: 1,
    ArrowUp: -7,
    ArrowDown: 7,
    Home: -weekday,
    End: 6 - weekday,
  };
  if (key in by)
    return new Date(from.getFullYear(), from.getMonth(), from.getDate() + (by[key] ?? 0));
  if (key !== "PageUp" && key !== "PageDown") return null;
  const mo = from.getMonth() + (key === "PageUp" ? -1 : 1);
  const last = new Date(from.getFullYear(), mo + 1, 0).getDate();
  return new Date(from.getFullYear(), mo, Math.min(from.getDate(), last));
}

function DayCell({
  plan,
  now,
  zone,
  chosen,
  meetings,
  state,
  onPick,
}: {
  plan: DayPlan;
  now: number;
  zone: Zone;
  chosen: boolean;
  meetings: readonly CalendarMeeting[];
  state: "reading" | "failed" | "ready";
  onPick: () => void;
}) {
  const { date } = plan;
  const away = daysFrom(plan.start, now, zone);
  const full = date.toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric" });
  const calls = meetings.filter((m) => !isAllDay(m)).length;
  const said =
    state !== "ready"
      ? ""
      : meetings.length
        ? `${calls ? `${calls} meeting${calls === 1 ? "" : "s"}` : "no meetings"}${meetings.length > calls ? `, ${meetings.length - calls} all day` : ""}`
        : "nothing scheduled";
  const names = meetings.map((m) => `${timeOf(m, zone)}, ${meetingName(m)}`).join("\n");
  return (
    <button
      type="button"
      data-raw="tile"
      className={cn(
        "day-key",
        away === 0 && "today",
        away < 0 && "past-day",
        date.getDay() % 6 === 0 && "rest-day",
      )}
      data-d={date.getDate()}
      tabIndex={chosen ? 0 : -1}
      aria-label={`${full}${away === 0 ? ", today" : ""}${said ? `, ${said}` : ""}`}
      aria-current={away === 0 ? "date" : undefined}
      aria-pressed={chosen}
      title={names || undefined}
      onClick={onPick}
    >
      <span aria-hidden="true" className="day-letter">
        {date.toLocaleDateString("en-US", { weekday: "narrow" })}
      </span>
      <span aria-hidden="true" className="day-number">
        {date.getDate()}
      </span>
      <span
        aria-hidden="true"
        data-light="dawn"
        className="day-line"
        data-reading={state === "reading" ? "" : undefined}
      >
        {plan.allDay.length > 0 && <i data-all-day="" />}
        {plan.leaves.map(({ m, left, lasts }) => (
          <i
            key={m.id}
            className={cn(isOver(m, now, zone) && "over")}
            style={{
              left: `${(left / plan.width) * 100}%`,
              width: `${(lasts / plan.width) * 100}%`,
            }}
          />
        ))}
      </span>
    </button>
  );
}
