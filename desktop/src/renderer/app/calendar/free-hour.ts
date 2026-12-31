// The free time under the pointer on a day's own hours, Day's lane or Week's column: a press takes
// half an hour, a pull takes as long as it is pulled. It is the pointer's own way; New meeting
// makes the same from the keyboard. Escape while it is pulled puts it back.
import { type PointerEvent as ReactPointerEvent, useRef, useState } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import { untilLetGo } from "../../lib/until-let-go";
import { isAllDay } from "./calendar-words";
import type { Span } from "./day-ribbon";

const STEP_MS = 15 * 60_000;
const HALF_HOUR = 2 * STEP_MS;
/** Farther than this and a press is a pull. */
const PULL_PX = 5;
const snap = (t: number, how: (n: number) => number) => how(t / STEP_MS) * STEP_MS;

/** The hours a day is drawn over, what stands on them, and the time now. */
export interface FreeDay {
  start: number;
  end: number;
  meetings: readonly CalendarMeeting[];
  now: number;
}

/** The half hour a press at `t` takes, cut short by the next meeting; null where the time is gone
 * or taken. */
export function freeSlot({ end: last, meetings, now }: FreeDay, t: number): Span | null {
  const start = Math.max(snap(t, Math.floor), snap(now, Math.ceil));
  if (t < now || start > t + STEP_MS) return null;
  const held = meetings.filter((m) => !m.flags?.declined && !isAllDay(m));
  if (held.some((m) => Date.parse(m.start) <= start && Date.parse(m.end) > start)) return null;
  const next = Math.min(last, ...held.map((m) => Date.parse(m.start)).filter((at) => at > start));
  const end = Math.min(start + HALF_HOUR, next);
  return end - start < STEP_MS ? null : { start, end };
}

/** The time drawn from `from` to a pull at `t`, either way, to the quarter hour. */
export function pulledSlot({ start, end, now }: FreeDay, from: number, t: number): Span {
  const first = Math.min(from, Math.max(start, snap(now, Math.ceil)));
  const to = Math.min(end, Math.max(first, snap(t, Math.round)));
  return to > from ? { start: from, end: to } : { start: to, end: from + STEP_MS };
}

const sameSpan = (a: Span | null, b: Span | null) => a?.start === b?.start && a?.end === b?.end;

type Hand = ReactPointerEvent<HTMLElement>;

/** `timeAt` is the time where the pointer is on `ground`; what is let go is `onMake`'s. */
export function useFreeHour(
  day: FreeDay,
  timeAt: (at: { clientX: number; clientY: number }, ground: DOMRect) => number,
  onMake: ((slot: Span) => void) | undefined,
) {
  const [slot, setSlot] = useState<Span | null>(null);
  const held = useRef(false);
  if (!onMake) return { slot: null, hand: {} };
  const offer = (next: Span | null) => setSlot((was) => (sameSpan(was, next) ? was : next));
  /** A meeting under the pointer is its own to press. */
  const taken = (event: Hand) =>
    event.pointerType === "touch" ||
    (event.target instanceof Element && !!event.target.closest("[data-on-hours]"));
  const freeUnder = (event: Hand) =>
    taken(event) ? null : freeSlot(day, timeAt(event, event.currentTarget.getBoundingClientRect()));
  const hand = {
    onPointerMove: (event: Hand) => {
      if (!held.current) offer(freeUnder(event));
    },
    onPointerDown: (event: Hand) => {
      const free = event.button === 0 ? freeUnder(event) : null;
      if (!free) return;
      event.preventDefault();
      const ground = event.currentTarget;
      const from = { x: event.clientX, y: event.clientY };
      let taking = free;
      let pulled = false;
      held.current = true;
      offer(free);
      const letGo = () => {
        held.current = false;
        setSlot(null);
      };
      untilLetGo({
        move: (moved) => {
          pulled = pulled || Math.hypot(moved.clientX - from.x, moved.clientY - from.y) >= PULL_PX;
          if (!pulled) return;
          taking = pulledSlot(day, free.start, timeAt(moved, ground.getBoundingClientRect()));
          offer(taking);
        },
        drop: () => {
          letGo();
          onMake(taking);
        },
        back: letGo,
      });
    },
    onPointerLeave: () => {
      if (!held.current) setSlot(null);
    },
  };
  return { slot, hand };
}
