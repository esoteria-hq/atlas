// A page that goes sideways: its things stand side by side in named groups along one lane, and the
// rule under them, Home's clock's own, says where the user is and pulls them along. A wheel,
// two fingers, the arrows and the rule all move it; a lane that fits has no rule and stays still.
import {
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { laidIn } from "../lib/laid-out";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { type Cancel, nextFrame } from "../lib/timers";
import { cn } from "../lib/utils";
import { $walked } from "../store/walked";
import { Icon } from "./icon";
import { inField } from "./open-layer";
import "./pile.css";

/** One thing on the lane, as the rule draws it. */
interface Mark {
  /** Where it starts and ends, 0 to 1 of the lane. */
  readonly from: number;
  readonly to: number;
  readonly light: string | undefined;
  /** What it is called, said over the rule as the pointer passes its mark. */
  readonly name: string;
}

interface Stop {
  readonly name: string;
  readonly at: number;
  readonly x: number;
}

interface Ground {
  readonly marks: readonly Mark[];
  readonly stops: readonly Stop[];
  /** How much of the lane is in view, 0 to 1; 1 when all of it fits. */
  readonly view: number;
  /** Where each thing starts and ends, in pixels along it: how many are out of sight each way. */
  readonly things: readonly (readonly [number, number])[];
}

const NOWHERE: Ground = { marks: [], stops: [], view: 1, things: [] };

/** The least between the last thing and the sheet's edge for the lane to stand still. */
const END_ROOM = 20;

/** A wheel's click is this big or bigger; fingers move in smaller steps. */
const CLICK_PX = 40;
/** How much of the way is left after a sixtieth of a second: the same glide on any screen. */
const GLIDE = 0.2;
const SIXTIETH = 1_000 / 60;
/** A throw runs on for as far as it would have gone in this long. */
const THROW_MS = 320;
/** In pixels a millisecond: a flick goes about a window along, never to the far end. */
const FASTEST = 3.5;
/** The keys that go a view along, or to an end. */
const FAR: Readonly<Record<string, number>> = { PageDown: 1, PageUp: -1, End: 2, Home: -2 };
/** What a press belongs to; the rest of the lane is bare ground. Of the roles, only those that are
 * pressed: a tab's panel or a group round the lane's things is ground like any other. */
const PRESSED = ["button", "link", "tab", "option", "radio", "checkbox", "switch", "slider"];
const HELD = [
  "[data-walk-item]",
  "button, a, input, textarea, select, [contenteditable='true']",
  "[role^='menuitem'], [role='textbox'], [role='combobox']",
  ...PRESSED.map((role) => `[role='${role}']`),
].join(", ");

export function Walk({
  label,
  className,
  laneClass,
  flat = false,
  children,
}: {
  /** What the lane holds, for a screen reader. */
  label: string;
  /** Its things are lines or marks, not cards: none goes behind another. */
  flat?: boolean;
  className?: string | undefined;
  laneClass?: string | undefined;
  children: ReactNode;
}) {
  const lane = useRef<HTMLDivElement>(null);
  const ground = useGround(lane);
  const go = useStride(lane);
  return (
    <div className={cn("walk flex min-h-0 flex-1 flex-col", className)} data-walk="">
      <div
        ref={lane}
        role="region"
        aria-label={label}
        tabIndex={ground.view < 1 ? 0 : -1}
        data-walk-lane=""
        data-flat={flat ? "" : undefined}
        className={cn("walk-lane relative flex min-h-0 flex-1 outline-none", laneClass)}
      >
        {children}
      </div>
      <More to={-1} ground={ground} lane={lane} go={go} />
      <More to={1} ground={ground} lane={lane} go={go} />
      <Rule ground={ground} lane={lane} go={go} />
    </div>
  );
}

/** A named stretch of the lane. Its name stays in view while any of it is. */
export function WalkGroup({
  name,
  count,
  lead,
  keys,
  className,
  children,
}: {
  name: string;
  count?: number | undefined;
  /** Before its name: a day's leaf, an app's mark. */
  lead?: ReactNode | undefined;
  /** After its name: a key that acts on the whole group. */
  keys?: ReactNode | undefined;
  /** How its things stand: `walk-rows` for two or more to a column. */
  className?: string | undefined;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={name}
      data-walk-stop={name}
      className="flex min-h-0 flex-none flex-col gap-3"
    >
      <div className="walk-name sticky left-0 flex h-8 w-max flex-none items-center gap-2">
        {lead}
        <h2 className="m-0 text-meta font-medium text-ink">
          {name}
          {count !== undefined && (
            <>
              {" "}
              <span className="font-normal text-ink-3">· {count}</span>
            </>
          )}
        </h2>
        {keys}
      </div>
      <div className={cn("flex min-h-0 flex-1 gap-3", className)}>{children}</div>
    </section>
  );
}

/** What stands on the lane, measured: its groups by `data-walk-stop`, its things by
 * `data-walk-item`, whose value names the light it is marked in. */
function useGround(lane: RefObject<HTMLDivElement | null>): Ground {
  const [ground, setGround] = useState(NOWHERE);
  useLayoutEffect(() => {
    const node = lane.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    let frame: Cancel | null = null;
    const measure = () => {
      frame = null;
      // What stands at the end, not the room kept after it, says whether there is more.
      const last = node.lastElementChild;
      const end = last instanceof HTMLElement ? leftIn(node, last) + last.offsetWidth : 0;
      const fits = end > 0 && end <= node.clientWidth - END_ROOM;
      node.toggleAttribute("data-fits", fits);
      const whole = node.scrollWidth;
      if (fits || whole <= node.clientWidth + 2) {
        setGround((was) => (was.view === 1 ? was : NOWHERE));
        return;
      }
      const span = (one: HTMLElement) => {
        const left = leftIn(node, one);
        return [left / whole, (left + one.offsetWidth) / whole] as const;
      };
      const marks = new Map<number, Mark>();
      const things: [number, number][] = [];
      for (const one of node.querySelectorAll<HTMLElement>("[data-walk-item]")) {
        const [from, to] = span(one);
        const key = Math.round(from * whole);
        things.push([key, Math.round(to * whole)]);
        const light = one.dataset.walkItem || undefined;
        const was = marks.get(key);
        // Things over each other share a mark, in the first one's light.
        marks.set(key, {
          from,
          to: Math.max(to, was?.to ?? 0),
          light: was?.light ?? light,
          name: [was?.name, nameOf(one)].filter(Boolean).join(", "),
        });
      }
      const stops = [...node.querySelectorAll<HTMLElement>("[data-walk-stop]")].map((one) => {
        const [at] = span(one);
        return { name: one.dataset.walkStop ?? "", at, x: at * whole };
      });
      const next = {
        marks: thinned([...marks.values()].sort((a, b) => a.from - b.from)),
        stops,
        view: node.clientWidth / whole,
        things,
      };
      setGround((was) => (JSON.stringify(was) === JSON.stringify(next) ? was : next));
    };
    const soon = () => {
      if (!frame) frame = nextFrame(measure);
    };
    measure();
    const sized = new ResizeObserver(soon);
    sized.observe(node);
    for (const child of node.children) sized.observe(child);
    const changed = new MutationObserver(() => {
      for (const child of node.children) sized.observe(child);
      soon();
    });
    changed.observe(node, { childList: true, subtree: true });
    return () => {
      sized.disconnect();
      changed.disconnect();
      frame?.();
    };
  }, [lane]);
  return ground;
}

/** How far along the lane a thing stands, laid out: what is mid-move is where it is going. */
const leftIn = (lane: HTMLElement, one: HTMLElement): number => laidIn(lane, one).left;

const gutterOf = (node: HTMLElement) =>
  Number.parseFloat(getComputedStyle(node).scrollPaddingLeft) || 0;
const itemOf = (target: EventTarget | null) =>
  target instanceof Element ? target.closest<HTMLElement>("[data-walk-item]") : null;
/** Whether cards go behind one another here at all (pile.css). */
const pilesUp = (node: HTMLElement) =>
  node.dataset.flat === undefined &&
  !prefersReducedMotion() &&
  typeof CSS !== "undefined" &&
  !!CSS.supports?.("animation-timeline: view()");

/** Less than this of a thing in view and it is counted with those out of sight. */
const EDGE_PX = 56;
/** The room the pile at a lane's end takes, over the last card in the clear. */
const PILE_PX = 36;
/** Where the lane would stand with all of a thing in the clear, null when it is; by where the lane
 * has it, not by where it is drawn. */
function cleared(lane: HTMLElement, one: HTMLElement): number | null {
  const most = lane.scrollWidth - lane.clientWidth;
  if (most < 2) return null;
  const gutter = gutterOf(lane);
  const left = leftIn(lane, one);
  const from = lane.scrollLeft + gutter;
  const to = lane.scrollLeft + lane.clientWidth - PILE_PX;
  const right = left + one.offsetWidth;
  if (left >= from - 2 && (right <= to || lane.scrollLeft >= most - 2)) return null;
  const wide = right - left > to - from;
  return left < from || wide ? left - gutter : right + PILE_PX + 12 - lane.clientWidth;
}
/** Whether so little of a thing shows that a press on it asks for it, not for what it opens. */
function inPile(lane: HTMLElement, one: HTMLElement): boolean {
  if (one.dataset.unpiled !== undefined) return false;
  if (cleared(lane, one) === null) return false;
  const left = leftIn(lane, one) - lane.scrollLeft;
  const shows = Math.min(
    lane.clientWidth - PILE_PX - left,
    left + one.offsetWidth - gutterOf(lane) + PILE_PX / 2,
  );
  return shows < Math.max(64, one.offsetWidth / 3);
}

/** What a thing calls itself: its `data-walk-name`, else its label or its first heavy words. */
function nameOf(one: HTMLElement): string {
  const said = one.dataset.walkName ?? one.getAttribute("aria-label");
  const words = said ?? one.querySelector("h2, h3, b, strong, .font-medium")?.textContent ?? "";
  return words.trim().slice(0, 60);
}

/** At most a mark every few pixels of the rule, however many things there are. */
const MARK_ROOM = 4 / 560;
function thinned(marks: readonly Mark[]): readonly Mark[] {
  let last = Number.NEGATIVE_INFINITY;
  return marks.filter((mark) => {
    if (mark.from - last < MARK_ROOM) return false;
    last = mark.from;
    return true;
  });
}

/** Whether `el` or something round it, inside `within`, can still go up or down by `by`. */
function goesDown(el: EventTarget | null, within: Element, by: number): boolean {
  for (let at = el instanceof Element ? el : null; at; at = at.parentElement) {
    if (at.scrollHeight > at.clientHeight + 1) {
      const { overflowY } = getComputedStyle(at);
      const room = by > 0 ? at.scrollHeight - at.clientHeight - at.scrollTop : at.scrollTop;
      if ((overflowY === "auto" || overflowY === "scroll") && room > 1) return true;
    }
    if (at === within) break;
  }
  return false;
}

/** Moves the lane: `go` glides it to a place, and a wheel, the arrows and scrolling do the rest. */
function useStride(lane: RefObject<HTMLDivElement | null>): (x: number, now?: boolean) => void {
  const glide = useRef<(x: number, now?: boolean) => void>(() => undefined);
  useEffect(() => {
    const node = lane.current;
    if (!node) return;
    let to: number | null = null;
    let frame: Cancel | null = null;
    const most = () => node.scrollWidth - node.clientWidth;
    let stepped = 0;
    let at = 0;
    const step = () => {
      frame = null;
      if (to === null) return;
      const now = performance.now();
      const since = Math.min(3, Math.max(0.25, (now - stepped) / SIXTIETH));
      stepped = now;
      // Kept beside the scroller, which rounds what it is given.
      if (Math.abs(at - node.scrollLeft) > 2) at = node.scrollLeft;
      const left = to - at;
      if (Math.abs(left) < 1) {
        node.scrollLeft = to;
        to = null;
        delete node.dataset.gliding;
        return;
      }
      at += left * (1 - (1 - GLIDE) ** since);
      node.scrollLeft = at;
      frame = nextFrame(step);
    };
    glide.current = (x, now = false) => {
      to = Math.max(0, Math.min(most(), x));
      node.dataset.gliding = "";
      if (now || prefersReducedMotion()) {
        node.scrollLeft = to;
        to = null;
        delete node.dataset.gliding;
      } else if (!frame) {
        stepped = performance.now() - SIXTIETH;
        at = node.scrollLeft;
        frame = nextFrame(step);
      }
    };
    // Turned over the page's head too, where the lane is the only thing that goes anywhere.
    const page = node.closest("main") ?? node;
    const wheel = (event: WheelEvent) => {
      if (event.ctrlKey || event.defaultPrevented) return;
      const over = event.target instanceof Node && node.contains(event.target);
      if (!over && page.querySelectorAll("[data-walk-lane]").length > 1) return;
      if (Math.abs(event.deltaX) >= Math.abs(event.deltaY)) {
        to = null;
        if (!over) node.scrollLeft += event.deltaX;
        return;
      }
      if (most() < 2) return;
      if (goesDown(event.target, page, event.deltaY)) return;
      event.preventDefault();
      const by = event.deltaMode === 1 ? event.deltaY * 32 : event.deltaY;
      if (Math.abs(by) >= CLICK_PX) glide.current((to ?? node.scrollLeft) + by * 1.4);
      else {
        to = null;
        node.scrollLeft += by;
      }
    };
    // Taken by its bare ground, the lane comes along with the hand and runs on when thrown.
    let hold: { x: number; from: number; since: number; at: number; pace: number } | null = null;
    const down = (event: PointerEvent) => {
      if (event.button !== 0 || event.pointerType !== "mouse" || most() < 2) return;
      if (!(event.target instanceof Element)) return;
      const taken = event.target.closest(HELD);
      if (taken && taken !== node && node.contains(taken)) return;
      // Not a selection of the words it passes over.
      event.preventDefault();
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      to = null;
      const now = performance.now();
      hold = { x: event.clientX, from: node.scrollLeft, since: now, at: now, pace: 0 };
      node.setPointerCapture?.(event.pointerId);
      node.dataset.held = "";
    };
    const move = (event: PointerEvent) => {
      if (!hold) return;
      const now = performance.now();
      const was = node.scrollLeft;
      node.scrollLeft = hold.from - (event.clientX - hold.x);
      const since = Math.max(1, now - hold.at);
      hold.pace = hold.pace * 0.6 + ((node.scrollLeft - was) / since) * 0.4;
      hold.at = now;
    };
    const up = () => {
      if (!hold) return;
      const { pace, at, since } = hold;
      hold = null;
      delete node.dataset.held;
      const now = performance.now();
      const fast = Math.max(-FASTEST, Math.min(FASTEST, pace));
      // A throw is a pull that was still going as it was let go, not a twitch.
      if (now - at < 60 && now - since > 40 && Math.abs(pace) > 0.15)
        glide.current(node.scrollLeft + fast * THROW_MS);
    };
    // What the user has at the start of the frame, or that they are at the lane's end: a window
    // made narrower, or a row come or gone, leaves it there.
    let stands: { one: HTMLElement; off: number } | "end" | null = null;
    let wide = node.clientWidth;
    const note = () => {
      if (node.clientWidth !== wide || node.scrollLeft < 4) {
        if (node.clientWidth === wide) stands = null;
        return;
      }
      if (node.scrollLeft >= most() - 4) {
        stands = "end";
        return;
      }
      for (const one of node.querySelectorAll<HTMLElement>("[data-walk-item]")) {
        const off = leftIn(node, one) - node.scrollLeft;
        if (off + one.offsetWidth / 2 < 0) continue;
        stands = { one, off };
        return;
      }
    };
    const resized = () => {
      if (node.clientWidth !== wide) {
        wide = node.clientWidth;
        if (stands === "end") node.scrollLeft = most();
        else if (stands?.one.isConnected) node.scrollLeft = leftIn(node, stands.one) - stands.off;
      }
      scrolled();
    };
    const scrolled = () => {
      note();
      const most_ = most();
      node.toggleAttribute("data-more-left", node.scrollLeft > 4);
      node.toggleAttribute("data-more-right", node.scrollLeft < most_ - 4);
      $walked.set(node.scrollLeft);
    };
    const key = (event: KeyboardEvent) => {
      const by = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
      const far = FAR[event.key];
      if (!by && far === undefined) return;
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      const on = document.activeElement;
      const free =
        !on ||
        on === document.body ||
        on === node ||
        on.tagName === "MAIN" ||
        !!node.parentElement?.querySelector(".walk-rule-row")?.contains(on);
      if (!free || inField(event.target) || most() < 2) return;
      event.preventDefault();
      const from = to ?? node.scrollLeft;
      if (by) glide.current(stepFrom(node, from, by));
      else if (far !== undefined && Math.abs(far) === 1)
        glide.current(stepFrom(node, from + far * node.clientWidth * 0.72, far > 0 ? 1 : -1));
      else glide.current(far === 2 ? most() : 0);
    };
    // A press on the edge of a card in a pile brings the lane to that card; it opens nothing. What
    // it was is settled as the button goes down: focus alone would bring it into view by the time
    // it comes up, and the press would open it.
    let edge: HTMLElement | null = null;
    const pressed = (event: MouseEvent) => {
      const one = pilesUp(node) && itemOf(event.target);
      edge = one && inPile(node, one) ? one : null;
      if (edge) event.preventDefault();
    };
    const drawn = (event: MouseEvent) => {
      const one = edge ?? (event.detail > 0 && pilesUp(node) && itemOf(event.target));
      const brings = !!one && (!!edge || inPile(node, one));
      edge = null;
      if (!one || !brings) return;
      event.preventDefault();
      event.stopPropagation();
      // To the start of the view, so one press shows a whole view more, never one card.
      glide.current(leftIn(node, one) - gutterOf(node));
    };
    // The keyboard's way to it is the same: focus never rests on something under another.
    const reached = (event: FocusEvent) => {
      const one = pilesUp(node) && itemOf(event.target);
      if (!one || document.documentElement.dataset.keyboard === undefined) return;
      const x = cleared(node, one);
      if (x !== null) glide.current(x);
    };
    node.addEventListener("mousedown", pressed, true);
    node.addEventListener("click", drawn, true);
    node.addEventListener("focusin", reached);
    node.addEventListener("pointerdown", down);
    node.addEventListener("pointermove", move);
    node.addEventListener("pointerup", up);
    node.addEventListener("pointercancel", up);
    page.addEventListener("wheel", wheel, { passive: false });
    node.addEventListener("scroll", scrolled, { passive: true });
    window.addEventListener("keydown", key);
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resized);
    sized?.observe(node);
    for (const child of node.children) sized?.observe(child);
    scrolled();
    return () => {
      node.removeEventListener("mousedown", pressed, true);
      node.removeEventListener("click", drawn, true);
      node.removeEventListener("focusin", reached);
      node.removeEventListener("pointerdown", down);
      node.removeEventListener("pointermove", move);
      node.removeEventListener("pointerup", up);
      node.removeEventListener("pointercancel", up);
      page.removeEventListener("wheel", wheel);
      node.removeEventListener("scroll", scrolled);
      window.removeEventListener("keydown", key);
      sized?.disconnect();
      frame?.();
      $walked.set(0);
    };
  }, [lane]);
  return (x, now) => glide.current(x, now);
}

/** The next thing's edge from `x`, one way or the other: a press of an arrow never lands between
 * two. */
function stepFrom(node: HTMLElement, x: number, by: 1 | -1): number {
  const gutter = Number.parseFloat(getComputedStyle(node).scrollPaddingLeft) || 0;
  const edges = [...node.querySelectorAll<HTMLElement>("[data-walk-item]")]
    .map((one) => Math.round(leftIn(node, one) - gutter))
    .sort((a, b) => a - b);
  const next =
    by > 0 ? edges.find((edge) => edge > x + 6) : edges.filter((edge) => edge < x - 6).at(-1);
  return next ?? (by > 0 ? node.scrollWidth : 0);
}

/** The rule: a mark for each thing, longer where a group starts, dark for what is in view. */
function Rule({
  ground,
  lane,
  go,
}: {
  ground: Ground;
  lane: RefObject<HTMLDivElement | null>;
  go: (x: number, now?: boolean) => void;
}) {
  const rule = useRef<HTMLDivElement>(null);
  const held = useRef<number | null>(null);
  const name = useRef<HTMLSpanElement>(null);
  const shown = ground.view < 1;
  useEffect(() => {
    const node = lane.current;
    const drawn = rule.current;
    if (!node || !drawn || !shown) return;
    const follow = () => {
      const whole = Math.max(1, node.scrollWidth);
      const from = node.scrollLeft / whole;
      const to = (node.scrollLeft + node.clientWidth) / whole;
      drawn.style.setProperty("--from", String(from));
      for (const mark of drawn.querySelectorAll<HTMLElement>("[data-mark]")) {
        const mid = Number(mark.dataset.mark);
        mark.toggleAttribute("data-seen", mid > from && mid < to);
      }
    };
    follow();
    node.addEventListener("scroll", follow, { passive: true });
    return () => node.removeEventListener("scroll", follow);
  }, [lane, ground, shown]);
  if (!shown) return <div aria-hidden="true" className="walk-rule-none" />;

  /** The marks rise under the pointer, and the nearest one's thing is named over it. */
  const touch = (on: HTMLElement, x: number | null) => {
    const box = on.getBoundingClientRect();
    let best: { off: number; mark: HTMLElement } | null = null;
    for (const mark of on.querySelectorAll<HTMLElement>("[data-mark]")) {
      const off = x === null ? 999 : box.left + mark.offsetLeft - x;
      mark.style.setProperty("--up", String(Math.round(Math.exp(-((off / 22) ** 2)) * 100) / 100));
      if (x !== null && (!best || Math.abs(off) < Math.abs(best.off))) best = { off, mark };
    }
    const tip = name.current;
    if (!tip) return;
    const words = best && Math.abs(best.off) < 16 ? (best.mark.dataset.name ?? "") : "";
    tip.toggleAttribute("data-shown", words !== "");
    if (!words || !best) return;
    tip.textContent = words;
    tip.style.left = `${best.mark.offsetLeft}px`;
  };
  const pull = (event: ReactPointerEvent<HTMLDivElement>, now: boolean) => {
    const node = lane.current;
    const box = rule.current?.getBoundingClientRect();
    if (!node || !box || held.current === null) return;
    const at = (event.clientX - box.left) / box.width;
    go((at - held.current) * node.scrollWidth, now);
  };
  const style: CSSProperties & Record<`--${string}`, string | number> = { "--view": ground.view };
  return (
    <div className="walk-rule-row">
      <div
        ref={rule}
        data-walk-rule=""
        style={style}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          const node = lane.current;
          const box = event.currentTarget.getBoundingClientRect();
          if (!node) return;
          const at = (event.clientX - box.left) / box.width;
          const from = node.scrollLeft / node.scrollWidth;
          // Held where it was taken; pressed outside what is in view, that comes to the middle.
          const inside = at >= from && at <= from + ground.view;
          held.current = inside ? at - from : ground.view / 2;
          event.currentTarget.setPointerCapture?.(event.pointerId);
          if (!inside) pull(event, false);
        }}
        onPointerMove={(event) => {
          if (held.current !== null) return pull(event, true);
          touch(event.currentTarget, event.clientX);
        }}
        onPointerLeave={(event) => touch(event.currentTarget, null)}
        onPointerUp={() => {
          held.current = null;
        }}
        onPointerCancel={() => {
          held.current = null;
        }}
      >
        <span aria-hidden="true" data-window="" />
        <span ref={name} aria-hidden="true" data-walk-tip="" />
        {ground.marks.map((mark) => (
          <i
            key={mark.from}
            aria-hidden="true"
            data-mark={(mark.from + mark.to) / 2}
            data-light={mark.light}
            data-name={mark.name}
            style={{ left: `round(${mark.from * 100}%, 1px)` }}
          />
        ))}
        {namesWithRoom(ground.stops).map((stop) => (
          <button
            key={`${stop.name}-${stop.at}`}
            type="button"
            data-raw="word"
            style={endsWith(stop) ? { right: 0 } : { left: `${stop.at * 100}%` }}
            onPointerDown={(event) => event.stopPropagation()}
            onClick={() => {
              const node = lane.current;
              const gutter = node
                ? Number.parseFloat(getComputedStyle(node).scrollPaddingLeft) || 0
                : 0;
              go(stop.x - gutter);
            }}
          >
            {stop.name}
          </button>
        ))}
      </div>
    </div>
  );
}

/** The key at an end of the lane, on the pile there: how many more are that way, and a view's
 * walk to them, the thing half in view first. */
function More({
  to,
  ground,
  lane,
  go,
}: {
  to: 1 | -1;
  ground: Ground;
  lane: RefObject<HTMLDivElement | null>;
  go: (x: number) => void;
}) {
  const count = useRef<HTMLSpanElement>(null);
  const { things, view } = ground;
  useEffect(() => {
    const node = lane.current;
    const said = count.current;
    if (!node || !said) return;
    const follow = () => {
      const from = node.scrollLeft + EDGE_PX;
      const end = node.scrollLeft + node.clientWidth - EDGE_PX;
      const more = things.filter(([left, right]) => (to > 0 ? left > end : right < from)).length;
      const words = more > 0 ? String(more) : "";
      if (said.textContent !== words) said.textContent = words;
      // Only the room kept after the last thing is that way: there is nothing to walk to.
      const cut = things.some(([left, right]) =>
        to > 0 ? right > end + EDGE_PX + 8 : left < from - EDGE_PX - 8,
      );
      const key = said.parentElement;
      key?.toggleAttribute("data-none", !cut);
      // At the end its key goes, and the keyboard goes on from the one that leads back.
      if (!cut && key && key === document.activeElement)
        key.parentElement
          ?.querySelector<HTMLElement>(".walk-more:not([data-none])")
          ?.focus({ preventScroll: true });
    };
    follow();
    node.addEventListener("scroll", follow, { passive: true });
    return () => node.removeEventListener("scroll", follow);
  }, [lane, things, to]);
  if (view >= 1) return null;
  const arrow = <Icon name={to > 0 ? "right" : "left"} size="s" />;
  return (
    <button
      type="button"
      data-raw="chip"
      aria-label={to > 0 ? "Further along" : "Back along"}
      data-walk-step={to > 0 ? "on" : "back"}
      onClick={() => {
        const node = lane.current;
        if (node) go(stepFrom(node, node.scrollLeft + to * node.clientWidth * 0.8, to));
      }}
      className="walk-more"
    >
      {to < 0 && arrow}
      <span ref={count} />
      {to > 0 && arrow}
    </button>
  );
}

/** A letter's width and the space after a name, on a rule this wide. */
const LETTER_PX = 6;
const NAME_GAP_PX = 14;
const RULE_PX = 560;

const wideOf = (stop: Stop) => stop.name.length * LETTER_PX;
/** Written from its mark it would run past the rule's end, so it ends there instead. */
const endsWith = (stop: Stop) => stop.at * RULE_PX + wideOf(stop) > RULE_PX;
const startOf = (stop: Stop) => (endsWith(stop) ? RULE_PX - wideOf(stop) : stop.at * RULE_PX);

/** The names there is room for, none written over another. The last is always said, for nothing
 * else tells there is something out there; then the longest stretches of the lane choose first.
 * */
function namesWithRoom(stops: readonly Stop[]): readonly Stop[] {
  const stretch = (stop: Stop) => (stops[stops.indexOf(stop) + 1]?.at ?? 1) - stop.at;
  const last = stops.at(-1);
  const said: Stop[] = last ? [last] : [];
  const over = (one: Stop, other: Stop) => {
    const [a, b] = one.at < other.at ? [one, other] : [other, one];
    return startOf(a) + wideOf(a) + NAME_GAP_PX > startOf(b);
  };
  for (const stop of [...stops].sort((a, b) => stretch(b) - stretch(a)))
    if (stop !== last && !said.some((one) => over(stop, one))) said.push(stop);
  return said.sort((a, b) => a.at - b.at);
}
