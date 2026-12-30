// Walking the Calendar's days: where the lane stands on arrival, the day it has been walked into,
// the strip's frame that goes along with it, and the keys that go from meeting to meeting.
import { type PointerEvent, type RefObject, useRef, useState } from "react";
import type { CalendarMeeting } from "../../api/meetings";
import { inField } from "../../components/open-layer";
import { showFocus } from "../../lib/keyboard-focus";
import { nextFrame } from "../../lib/timers";
import { untilLetGo } from "../../lib/until-let-go";
import { useLaneScroll } from "../../lib/use-lane-scroll";
import { $walked } from "../../store/walked";
import { focusFree, notePress, type PressNote } from "../shell/keep-place";
import type { Zone } from "../../lib/day-clock";
import { type DayPlan, dayAt, HOUR_PX, LEAF_PX, type Leaf, OPEN_PX, placeOf } from "./day-lane";
import { hourOn } from "./day-ribbon";

/** How far in what the user looks at stands: now, on arrival, and the day the page says. */
const LOOK = 0.34;

const gutterOf = (node: HTMLElement) =>
  Number.parseFloat(getComputedStyle(node).scrollPaddingLeft) || 0;
/** What is in view between the gutters. */
const roomOf = (node: HTMLElement) => node.clientWidth - 2 * gutterOf(node);

interface DayWalk {
  lane: RefObject<HTMLDivElement | null>;
  strip: RefObject<HTMLDivElement | null>;
  chip: RefObject<HTMLButtonElement | null>;
  /** The days near enough to draw. */
  drawn: readonly DayPlan[];
  /** Brings a place, in days and parts of a day from the lane's first, to the middle. */
  scrub: (days: number) => void;
  /** Where the lane stands, to put it back there. */
  mark: () => () => void;
  /** Takes hold of the lane by its hours. */
  pull: (event: PointerEvent<HTMLElement>) => void;
  /** Brings a meeting just opened whole into view. */
  showOpen: (id: string) => void;
  /** Puts the cursor on a meeting, once its day is drawn. */
  reach: (id: string) => void;
}

export function useDayWalk({
  plans,
  chosen,
  now,
  zone,
  open,
  asked,
  upNext,
  went,
  ready,
  onDay,
  onClose,
}: {
  plans: readonly DayPlan[];
  /** The chosen day's midnight. */
  chosen: number;
  now: number;
  zone: Zone;
  open: CalendarMeeting | null;
  /** The user went to that meeting by name. */
  asked: boolean;
  /** The user's next meeting, which a low window names over the lane while it is out of view. */
  upNext: CalendarMeeting | null;
  /** Changes each time the user picks a day, today or a meeting: the lane goes there. */
  went: string;
  /** The month has been read. */
  ready: boolean;
  /** Walked into another day. */
  onDay: (day: Date) => void;
  /** Puts away the meeting that stands open. */
  onClose: () => void;
}): DayWalk {
  const lane = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const chip = useRef<HTMLButtonElement>(null);
  /** The hour at the lane's start, which stays there while the ground under it changes. */
  const anchor = useRef<{ key: number; hour: number } | null>(null);
  const home = useRef<number | null>(null);
  const focusOn = useRef<string | null>(null);
  const [near, setNear] = useState({ from: chosen, to: chosen });
  const at = plans.findIndex((plan) => plan.key === chosen);

  const daysAt = (px: number) => {
    const plan = dayAt(plans, px);
    if (!plan) return 0;
    return plans.indexOf(plan) + Math.min(1, Math.max(0, (px - plan.x) / plan.width));
  };

  const { stride, go } = useLaneScroll(lane, {
    went,
    ready,
    ground: plans.map((plan) => `${plan.key}:${plan.from}:${plan.to}`).join(),
    held: () => {
      const was = anchor.current;
      const plan = was && plans.find((one) => one.key === was.key);
      if (!plan) return null;
      const x = placeOf(plan, was.hour);
      if (home.current !== null && lane.current) home.current += x - lane.current.scrollLeft;
      return x;
    },
    onGone: () => $walked.set(0),
    onScroll: (node) => {
      const x = node.scrollLeft;
      const wide = node.clientWidth;
      const edge = gutterOf(node);
      const began = home.current ?? x;
      home.current = began;
      $walked.set(x - began);
      frame(daysAt(x - edge) - 1, daysAt(x + wide - edge) - 1);
      chip.current?.toggleAttribute("data-seen", isWhole(upNext, x, roomOf(node)));
      const start = dayAt(plans, x);
      if (start) anchor.current = { key: start.key, hour: start.from + (x - start.x) / HOUR_PX };
      const from = dayAt(plans, x - wide)?.key ?? chosen;
      const to = dayAt(plans, x + wide * 2)?.key ?? chosen;
      if (from !== near.from || to !== near.to) setNear({ from, to });
      const looked = dayAt(plans, x + roomOf(node) * LOOK);
      if (looked && looked.key !== chosen && !stride.current?.sent()) onDay(looked.date);
    },
    arrival: (node) => {
      const plan = plans[at];
      if (!plan) return null;
      home.current = null;
      const room = roomOf(node);
      const today = now >= plan.start && now < plan.end;
      const nowAt = placeOf(plan, hourOn(plan.date, now, zone));
      const x = today ? nowAt - room * LOOK : plan.x;
      const leaf = plan.leaves.find((one) => one.m.id === open?.id);
      if (!leaf) return Math.max(plan.x, x);
      // Its open meeting whole, and now with it where both fit.
      const from = plan.x + leaf.left;
      const end = from + Math.max(OPEN_PX, leaf.width);
      // One that opened by itself never takes the lane back from now.
      if (from < x) return Math.max(plan.x, today && !asked ? x : from - 24);
      const least = end - room;
      if (!today || least <= nowAt - 12) return Math.max(plan.x, x, least);
      // Both don't fit: the meeting when it is soon, now when it is hours off.
      return least - nowAt < room / 2 ? least : Math.max(plan.x, x);
    },
    onKey: (event) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      if (inField(event.target)) return;
      const on = document.activeElement;
      const loose = !on || on === document.body || on === lane.current;
      const free = (where: string) => loose || on.matches(where);
      const by = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
      const page = event.key === "PageDown" ? 1 : event.key === "PageUp" ? -1 : 0;
      const end = event.key === "End" ? 1 : event.key === "Home" ? 0 : null;
      if ((by || page || end !== null) && !free("main, .leaf-head")) return;
      // A letter is the start of something said to Atlas (store/atlas-box.ts), so none is a key
      // here.
      if (!free("main, main *")) return;
      if (by) step(by);
      else if (page) turn(page);
      else if (end !== null) edge(end);
      else if (event.key === "Escape" && open) onClose();
      else return;
      event.preventDefault();
    },
  });

  /** The strip's frame round the hours in view, in days from the month's first; a strip wider
   * than its window goes along. */
  const frame = (from: number, to: number) => {
    const node = strip.current;
    const box = node?.parentElement;
    if (!node || !box) return;
    node.style.setProperty("--from", String(from));
    node.style.setProperty("--to", String(to));
    if (node.offsetWidth <= box.clientWidth) return;
    const middle = ((from + to) / 2 / (plans.length - 2)) * node.offsetWidth;
    box.scrollLeft = middle - box.clientWidth / 2;
  };

  /** A view along, a little of the last kept in sight. */
  const turn = (by: number) => {
    const node = lane.current;
    if (node) go(node.scrollLeft + by * roomOf(node) * 0.86);
  };
  /** The chosen day's first hour, or its last. */
  const edge = (end: 0 | 1) => {
    const node = lane.current;
    const plan = plans[at];
    if (node && plan) go(end ? plan.x + plan.width - roomOf(node) : plan.x);
  };

  /** Whether a meeting stands whole between the gutters. */
  const isWhole = (m: CalendarMeeting | null, x: number, room: number) => {
    const found = m && all().find(({ leaf }) => leaf.m.id === m.id);
    if (!found) return false;
    const from = found.plan.x + found.leaf.left;
    return from >= x - 1 && from + LEAF_PX <= x + room + 1;
  };

  /** Brings a leaf whole into view, where it stands. */
  const show = (plan: DayPlan, leaf: Leaf, wide: number) => {
    const node = lane.current;
    if (!node) return;
    const room = roomOf(node);
    const x = plan.x + leaf.left;
    const from = node.scrollLeft;
    if (Math.abs(x - from) > node.clientWidth * 2) go(x - room * LOOK);
    else if (x < from) go(x);
    else if (x + wide > from + room) go(x + wide - room);
  };

  const all = () => plans.flatMap((plan) => plan.leaves.map((leaf) => ({ plan, leaf })));
  const step = (by: 1 | -1) => {
    const leaves = all();
    const on = document.activeElement?.closest<HTMLElement>("[data-meeting-leaf]");
    const id = focusOn.current ?? on?.dataset.meetingLeaf;
    const here = leaves.findIndex(({ leaf }) => leaf.m.id === id);
    const x = lane.current?.scrollLeft ?? 0;
    const next =
      here >= 0
        ? leaves[here + by]
        : by > 0
          ? leaves.find(({ plan, leaf }) => plan.x + leaf.left >= x)
          : leaves.filter(({ plan, leaf }) => plan.x + leaf.left < x).at(-1);
    if (!next) return;
    focusOn.current = next.leaf.m.id;
    show(next.plan, next.leaf, next.leaf.width);
    focusSoon(notePress(), FRAMES);
  };
  /** The leaf may stand on a day not drawn yet. */
  const focusSoon = (press: PressNote, frames: number) => {
    const id = focusOn.current;
    if (!id) return;
    const leaves = lane.current?.querySelectorAll<HTMLElement>("[data-meeting-leaf]") ?? [];
    const key = [...leaves]
      .find((one) => one.dataset.meetingLeaf === id)
      ?.querySelector<HTMLElement>(".leaf-head");
    if (!key && frames > 0) {
      nextFrame(() => focusSoon(press, frames - 1));
      return;
    }
    focusOn.current = null;
    if (!key || !focusFree(key.closest("main"), press)) return;
    // Come to by a press of the pointer, it has the cursor and no ring.
    if (document.documentElement.dataset.keyboard === undefined) key.focus({ preventScroll: true });
    else showFocus(key);
  };

  return {
    lane,
    strip,
    chip,
    drawn: plans.filter(
      (plan, i) => (plan.key >= near.from && plan.key <= near.to) || Math.abs(i - at) <= 1,
    ),
    scrub: (days) => {
      const node = lane.current;
      const plan = plans[Math.floor(days)];
      if (node && plan) stride.current?.pull(plan.x + (days % 1) * plan.width - roomOf(node) / 2);
    },
    mark: () => {
      const was = lane.current?.scrollLeft ?? 0;
      return () => go(was);
    },
    reach: (id) => {
      focusOn.current = id;
      focusSoon(notePress(), FRAMES);
    },
    showOpen: (id) => {
      const found = all().find(({ leaf }) => leaf.m.id === id);
      if (found) show(found.plan, found.leaf, Math.max(OPEN_PX, found.leaf.width));
    },
    // As a strip of film is pulled: let go of, it runs on a little.
    pull: (down) => {
      const node = lane.current;
      if (down.button !== 0 || !node) return;
      down.preventDefault();
      const from = node.scrollLeft + down.clientX;
      let last = { x: down.clientX, at: down.timeStamp };
      let speed = 0;
      node.dataset.pulled = "";
      const move = (event: globalThis.PointerEvent) => {
        const passed = Math.max(1, event.timeStamp - last.at);
        speed = 0.6 * ((last.x - event.clientX) / passed) + 0.4 * speed;
        last = { x: event.clientX, at: event.timeStamp };
        stride.current?.pull(from - event.clientX);
      };
      const began = node.scrollLeft;
      untilLetGo({
        move,
        drop: (event) => {
          delete node.dataset.pulled;
          if (event.timeStamp - last.at < 80) stride.current?.toss(speed);
        },
        back: () => {
          delete node.dataset.pulled;
          go(began);
        },
      });
    },
  };
}

/** How many frames a leaf far along the lane has to be drawn in. */
const FRAMES = 40;
