// A part of the rail that scrolls inside itself (R81, R213, R214): no scrollbar at rest, and, at
// whichever edge has a row cut or hidden beyond it, one fading row (10.21 ruling 1): the last row
// whose first 22 px fit fades from 4 px under its top to 24 px under it (10.22 C2), and nothing is
// drawn under it, so no whole row is greyed and no sliver of a row is left. The top is the mirror. The open rail's middle and
// chat list and the folded rail's middle wear it; their rows carry `data-fade-row`.
import { type ReactNode, useRef } from "react";
import { type Cancel, nextFrame } from "../lib/timers";
import { cn } from "../lib/utils";

/** One mask: transparent above `--fade-top`, black from `--fade-top-end` to `--fade-foot-start`,
 * transparent from `--fade-foot`, each in px from the box's top; the fade runs from 4 px under the
 * fading row's top to 24 px under it. 10.22 C1: it is on only while a row is cut or hidden past an
 * edge, so a box that fits carries no mask at all. */
const FADE =
  "[&[data-more]]:[mask-image:linear-gradient(to_bottom,transparent_var(--fade-top),#000_var(--fade-top-end),#000_var(--fade-foot-start),transparent_var(--fade-foot))] [&[data-scrolled-off]]:[mask-image:linear-gradient(to_bottom,transparent_var(--fade-top),#000_var(--fade-top-end),#000_var(--fade-foot-start),transparent_var(--fade-foot))]";
/** A row wholly past the drawn band is not seen, so it takes no pointer; it keeps its Tab stop. */
const HIDDEN_ROWS_TAKE_NO_POINTER =
  "[&_[data-fade-out]]:pointer-events-none [&_[data-fade-out-outer]]:pointer-events-none";
/** 10.13 ruling 1, 10.14, 10.21: while the keyboard's place is inside this box, a key the keyboard
 * brings in lands clear of the fading row: 32 px and the keys' 8 px margin clear the largest gap
 * (16 px) and the next row's 24 px. A mark the page brings in while focus is elsewhere (an arrival,
 * a come-back), and a pointer user's scroll, are untouched. */
const KEY_CLEAR_OF_FADE = "[:root[data-keyboard]_&:focus-within]:scroll-py-8";

/** How much of a fading row must be in the box, and how long the fade is. */
const PEEK = 22;
const FADE_LENGTH = 24;
/** A focus ring's reach past its key (#349's 4 px of room): the fade starts this far under the
 * fading row's top, so the ring or the lit pill of the row above is never under it (10.22 C2). */
const RING = 4;

/** The scroll each box was last given by `bringClear`, so a resize can tell a scroll the rail made
 * from one a person made (10.22 C3). */
const kept = new WeakMap<HTMLElement, number>();

interface Box {
  element: HTMLElement;
  top: number;
  foot: number;
}

/** The box's rows, top to foot, each by the part of it inside any nested fading box between it and
 * this one (none, if under 1 px of it is). */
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
  /** The rows cut or hidden past each edge. */
  more: boolean;
  off: boolean;
  footRow: Box | null;
  topRow: Box | null;
  /** In px from the box's top: the drawn band's start and end, and where each fade runs. */
  topStart: number;
  topEnd: number;
  footStart: number;
  footEnd: number;
}

/** Where the fade sits in `box` (10.21 F2). */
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
      // No row qualifies: today's 24 px at the box's edge.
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

/** The nearest fading box a row is in. */
const nearest = (row: HTMLElement) => row.parentElement?.closest<HTMLElement>("[data-fade-scroll]");

/**
 * Brings `row` clear in `box` (10.21 ruling 1): nothing if it is whole and not a fading row; else
 * the least scroll that leaves it whole in full ink with the next row (or, going up, the one
 * before) as the one fading row, or the list's end (its start) when what would stay hidden is
 * less than one fading row. Reads the rows' boxes, not the padding or the margin.
 */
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

/** The marks one box set on rows, so a measure takes back only its own, the box's size when it
 * was last measured, so a resize is told from a measure the box's redraw asked for, and the
 * measure a change in its rows has asked for at the next frame. */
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
  /** A selector: after each resize of the box, the first matching row whose nearest fading box is
   * this one is brought clear (`bringClear`), unless the keyboard's place is inside the box. */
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
          // 10.21 addendum: while the keyboard's place is inside, its row is the one kept whole.
          const keyboardInside =
            document.documentElement.hasAttribute("data-keyboard") &&
            element.matches(":focus-within");
          if (keepClear && resized && !keyboardInside) {
            // 10.22 C3: a scroll the rail made goes back to the top first; the lit row is then
            // brought clear again only if it needs it. A person's own scroll is left alone.
            // A scroll the rail made is still the rail's when the browser has only pulled it back
            // to the list's end as the box grew.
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
        // Rows added, removed or reordered (the chats, by last activity) move with no resize and
        // no scroll: measure again, at most once a frame.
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
      // A list scrolling inside this box (the open middle's chats) moves rows this box fades or
      // hides too, so its own scroll and any scroll inside it both measure again.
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
