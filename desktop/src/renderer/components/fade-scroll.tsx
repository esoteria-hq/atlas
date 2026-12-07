// A part of the rail that scrolls inside itself: no scrollbar at rest, and one fading row at a cut
// edge.
import { type ReactNode, useRef } from "react";
import { type Cancel, nextFrame } from "../lib/timers";
import { cn } from "../lib/utils";

const FADE =
  "[&[data-more]]:[mask-image:linear-gradient(to_bottom,transparent_var(--fade-top),#000_var(--fade-top-end),#000_var(--fade-foot-start),transparent_var(--fade-foot))] [&[data-scrolled-off]]:[mask-image:linear-gradient(to_bottom,transparent_var(--fade-top),#000_var(--fade-top-end),#000_var(--fade-foot-start),transparent_var(--fade-foot))]";
const HIDDEN_ROWS_TAKE_NO_POINTER =
  "[&_[data-fade-out]]:pointer-events-none [&_[data-fade-out-outer]]:pointer-events-none";
const KEY_CLEAR_OF_FADE = "[:root[data-keyboard]_&:focus-within]:scroll-py-8";

const PEEK = 22;
const FADE_LENGTH = 24;
const RING = 4;

const kept = new WeakMap<HTMLElement, number>();

interface Box {
  element: HTMLElement;
  top: number;
  foot: number;
}

function rowsOf(box: HTMLElement): Box[] {
  const rows: Box[] = [];
  for (const element of box.querySelectorAll<HTMLElement>("[data-fade-row]")) {
    const rect = element.getBoundingClientRect();
    let top = rect.top;
    let foot = rect.bottom;
    for (
      let nest = element.parentElement?.closest<HTMLElement>("[data-fade-scroll]");
      nest && nest !== box;
      nest = nest.parentElement?.closest<HTMLElement>("[data-fade-scroll]")
    ) {
      const clip = nest.getBoundingClientRect();
      top = Math.max(top, clip.top);
      foot = Math.min(foot, clip.bottom);
    }
    if (foot - top >= 1) rows.push({ element, top, foot });
  }
  return rows.sort((a, b) => a.top - b.top);
}

interface Fade {
  more: boolean;
  off: boolean;
  footRow: Box | null;
  topRow: Box | null;
  topStart: number;
  topEnd: number;
  footStart: number;
  footEnd: number;
}

function fadeOf(box: HTMLElement, rows: readonly Box[]): Fade {
  const clip = box.getBoundingClientRect();
  const T = clip.top;
  const F = clip.bottom;
  const height = F - T;
  const more = rows.some((row) => row.foot > F + 1);
  const off = rows.some((row) => row.top < T - 1);
  let footRow = more
    ? (rows.filter((row) => row.top >= T && row.top + PEEK <= F).at(-1) ?? null)
    : null;
  let topRow = off ? (rows.find((row) => row.foot - PEEK >= T) ?? null) : null;
  let footStart = height;
  let footEnd = height;
  let topStart = 0;
  let topEnd = 0;
  const same = footRow !== null && footRow === topRow;
  if (same) {
    footRow = null;
    topRow = null;
  }
  if (more) {
    if (footRow) {
      footStart = footRow.top + RING - T;
      footEnd = Math.min(footRow.top + FADE_LENGTH, F) - T;
    } else {
      footStart = height - FADE_LENGTH;
    }
  }
  if (off) {
    if (topRow) {
      topEnd = topRow.foot - RING - T;
      topStart = Math.max(topRow.foot - FADE_LENGTH, T) - T;
    } else {
      topEnd = FADE_LENGTH;
    }
  }
  return { more, off, footRow, topRow, topStart, topEnd, footStart, footEnd };
}

const nearest = (row: HTMLElement) => row.parentElement?.closest<HTMLElement>("[data-fade-scroll]");

/**
 * Brings `row` clear in `box`: nothing if it is whole and not the fading row, else the least scroll
 * that leaves it whole with the next row as the one fading row. */
export function bringClear(box: HTMLElement, row: HTMLElement): void {
  const rows = rowsOf(box);
  const at = rows.findIndex((each) => each.element === row);
  const mine = rows[at];
  if (!mine) return;
  const clip = box.getBoundingClientRect();
  const { top, foot } = mine;
  const fade = fadeOf(box, rows);
  const whole = top >= clip.top - 1 && foot <= clip.bottom + 1;
  const end = box.scrollHeight - box.clientHeight;
  if (foot > clip.bottom + 1 || (whole && fade.footRow?.element === row)) {
    const next = rows[at + 1];
    const to = next ? box.scrollTop + next.top + FADE_LENGTH - clip.bottom : end;
    box.scrollTop = end - to < FADE_LENGTH ? end : to;
    kept.set(box, box.scrollTop);
    return;
  }
  if (top < clip.top - 1 || (whole && fade.topRow?.element === row)) {
    const before = rows[at - 1];
    const to = before ? box.scrollTop + before.foot - FADE_LENGTH - clip.top : 0;
    box.scrollTop = to < FADE_LENGTH ? 0 : to;
    kept.set(box, box.scrollTop);
  }
}

interface Marks {
  peek: Map<HTMLElement, string>;
  out: Map<HTMLElement, string>;
  size?: string;
  frame?: Cancel;
}

function paint(box: HTMLElement, marks: Marks): Fade {
  const rows = rowsOf(box);
  const fade = fadeOf(box, rows);
  const T = box.getBoundingClientRect().top;
  const peek = new Map<HTMLElement, string>();
  if (fade.footRow) peek.set(fade.footRow.element, "foot");
  if (fade.topRow) peek.set(fade.topRow.element, "top");
  const out = new Map<HTMLElement, string>();
  for (const row of rows)
    if (row.foot - T <= fade.topStart || row.top - T >= fade.footEnd)
      out.set(row.element, nearest(row.element) === box ? "data-fade-out" : "data-fade-out-outer");
  for (const [element, side] of marks.peek)
    if (peek.get(element) !== side && element.getAttribute("data-fade-peek") === side)
      element.removeAttribute("data-fade-peek");
  for (const [element, side] of peek) element.setAttribute("data-fade-peek", side);
  for (const [element, name] of marks.out)
    if (out.get(element) !== name) element.removeAttribute(name);
  for (const [element, name] of out) element.setAttribute(name, "");
  marks.peek = peek;
  marks.out = out;
  box.style.setProperty("--fade-top", `${fade.topStart}px`);
  box.style.setProperty("--fade-top-end", `${fade.topEnd}px`);
  box.style.setProperty("--fade-foot-start", fade.more ? `${fade.footStart}px` : "100%");
  box.style.setProperty("--fade-foot", fade.more ? `${fade.footEnd}px` : "100%");
  if (fade.more) box.setAttribute("data-more", "");
  else box.removeAttribute("data-more");
  if (fade.off) box.setAttribute("data-scrolled-off", "");
  else box.removeAttribute("data-scrolled-off");
  return fade;
}

export function FadeScroll({
  className,
  children,
  keepClear,
  ...data
}: {
  className?: string;
  children: ReactNode;
  /**
   * After each resize, the first row matching this selector is brought clear, unless the keyboard's
   * place is inside the box. */
  keepClear?: string;
} & Record<`data-${string}`, string>) {
  const marks = useRef<Marks>({ peek: new Map(), out: new Map() });
  return (
    <div
      {...data}
      data-fade-scroll=""
      ref={(element) => {
        if (!element) return;
        const seen = new ResizeObserver(() => {
          const size = `${element.clientWidth}x${element.clientHeight}`;
          const resized = marks.current.size !== size;
          marks.current.size = size;
          const keyboardInside =
            document.documentElement.hasAttribute("data-keyboard") &&
            element.matches(":focus-within");
          if (keepClear && resized && !keyboardInside) {
            // The browser pulls a scroll back to the list's end as the box grows; that is still the
            // rail's.
            const was = kept.get(element);
            const end = element.scrollHeight - element.clientHeight;
            if (
              was !== undefined &&
              element.scrollTop !== 0 &&
              Math.abs(element.scrollTop - Math.min(was, end)) < 1
            ) {
              kept.delete(element);
              element.scrollTop = 0;
            }
            const row = [...element.querySelectorAll<HTMLElement>(keepClear)].find(
              (each) => nearest(each) === element,
            );
            if (row) bringClear(element, row);
          }
          paint(element, marks.current);
        });
        seen.observe(element);
        if (element.firstElementChild) seen.observe(element.firstElementChild);
        // Rows added, removed or reordered fire no resize and no scroll: measure again, once a
        // frame.
        const changed = new MutationObserver(() => {
          if (marks.current.frame) return;
          marks.current.frame = nextFrame(() => {
            marks.current.frame = undefined;
            paint(element, marks.current);
          });
        });
        changed.observe(element, { childList: true, subtree: true });
        return () => {
          seen.disconnect();
          changed.disconnect();
          marks.current.frame?.();
          marks.current.frame = undefined;
        };
      }}
      onScrollCapture={(event) => paint(event.currentTarget, marks.current)}
      className={cn(
        "min-h-0 overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden",
        KEY_CLEAR_OF_FADE,
        FADE,
        HIDDEN_ROWS_TAKE_NO_POINTER,
        className,
      )}
    >
      {children}
    </div>
  );
}
