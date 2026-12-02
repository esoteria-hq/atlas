// One rule for what scrolls into view (RULINGS-R5-VERDICT R121, with the steward's change 5): the
// least move that shows a thing whole, never to the middle; never under a pinned label (its height
// plus 8 px stays clear at the top); 12 px clear of the pane's foot for a row, 20 px under an opened
// card's light where the window has room for it, else 12 px under its keys. An arrow's or a resize's
// scroll is instant; only bringing an opened or newly lit card into view is smooth (the browser's
// own smooth scroll), and instant under Reduce Motion. The roving list (a row by arrow), the opened card (`open-in-view.ts`)
// and the lit card (`lit-in-view.ts`) all scroll through `scrollTarget` and `bringIntoView`, so a
// card both opened and lit is scrolled once, to one place.
//
// The pane is found as origin/main's `scrollerOf` (`components/long-list.tsx`) finds it: `main`, else
// the nearest ancestor that scrolls. At the merge, import main's and delete the copy here. A long
// list (past 60 rows) scrolls its own rows through Legend List there; this rule is for what is
// drawn whole, so the two never move one pane twice.
import { prefersReducedMotion } from "./reduced-motion";
import { after, type Cancel, nextFrame } from "./timers";

/** Room kept under a pinned label, over the thing brought into view. */
export const UNDER_LABEL_PX = 8;
/** Room kept between a row and the pane's foot. */
export const ROW_CLEAR_PX = 12;
/** Room kept under an opened card's light, where the window allows. */
export const LIGHT_CLEAR_PX = 20;

/** The element that scrolls the page `element` is on: `main`, else the nearest ancestor that
 * scrolls (origin/main's `scrollerOf`, components/long-list.tsx). */
export function scrollerOf(element: HTMLElement): HTMLElement | null {
  for (let at = element.parentElement; at; at = at.parentElement) {
    if (at.tagName === "MAIN") return at;
    const { overflowY } = getComputedStyle(at);
    if (overflowY === "auto" || overflowY === "scroll") return at;
  }
  return null;
}

/** How far down from the pane's top a pinned label reaches over `element`: a sticky section label
 * (`SectionLabel`, Needs you's Now, Today and Whenever) pins within its own section, so only the
 * labels whose section holds `element` count; else 0. */
function pinnedOver(pane: HTMLElement, element: HTMLElement): number {
  let reach = 0;
  for (const label of pane.querySelectorAll<HTMLElement>("[data-section-label]")) {
    if (label.contains(element) || !label.parentElement?.contains(element)) continue;
    const style = getComputedStyle(label);
    if (style.position !== "sticky") continue;
    reach = Math.max(
      reach,
      (Number.parseFloat(style.top) || 0) + label.getBoundingClientRect().height,
    );
  }
  return reach;
}

/** Where the pane's scroll must stand for `element` to show whole, with `foot` px clear under it
 * and nothing pinned over its top; null when it already does. Taken from its place in the pane's
 * content, so a scroll still under way gives the same answer. A thing taller than the view keeps
 * its top in view. */
export function scrollTarget(element: HTMLElement, foot: number = ROW_CLEAR_PX): number | null {
  const pane = scrollerOf(element);
  if (!pane) return null;
  const box = element.getBoundingClientRect();
  const view = pane.getBoundingClientRect();
  const top = box.top - view.top + pane.scrollTop;
  const bottom = box.bottom - view.top + pane.scrollTop;
  const seen = Math.min(view.bottom, window.innerHeight) - view.top;
  const above = pinnedOver(pane, element) + UNDER_LABEL_PX;
  const highest = Math.max(0, top - above);
  if (top - above < pane.scrollTop) return highest;
  if (bottom + foot <= pane.scrollTop + seen) return null;
  return Math.min(bottom + foot - seen, highest);
}

/** The most one arrow press may move the pane beyond the height of the thing it lands on
 * (R121 as amended at checkpoint 13, D-b4). */
export const ARROW_CAP_PX = 24;

/** The section a pinned label heads around `element` (the innermost), or null. */
function sectionOf(pane: HTMLElement, element: HTMLElement): HTMLElement | null {
  let section: HTMLElement | null = null;
  for (const label of pane.querySelectorAll<HTMLElement>("[data-section-label]")) {
    const parent = label.parentElement;
    if (!parent || label.contains(element) || !parent.contains(element)) continue;
    if (!section || section.contains(parent)) section = parent;
  }
  return section;
}

/** The scroll positions at which `element` shows whole, clear of a pinned label and of the foot,
 * as [lowest, highest]; null when it is taller than the view. */
function wholeAt(pane: HTMLElement, element: HTMLElement, foot: number): [number, number] | null {
  const box = element.getBoundingClientRect();
  const view = pane.getBoundingClientRect();
  const top = box.top - view.top + pane.scrollTop;
  const bottom = box.bottom - view.top + pane.scrollTop;
  const seen = Math.min(view.bottom, window.innerHeight) - view.top;
  const lowest = Math.max(0, bottom + foot - seen);
  const highest = Math.max(0, top - pinnedOver(pane, element) - UNDER_LABEL_PX);
  return lowest <= highest ? [lowest, highest] : null;
}

/** An arrow's move onto `row` (R121, D-b4): the least move that shows it whole, and never more than
 * its height plus 24 px. When one of the next rows the same way (`ahead`, the nearest first) is in
 * another section, across a pinned label and the gap above it, the press also moves toward that
 * row as far as its own cap and the landed row allow, so the presses that follow land within their
 * caps too. Instant. */
export function arrowIntoView(row: HTMLElement, aheads: readonly HTMLElement[] = []): void {
  brought.watch?.(row, false);
  const pane = scrollerOf(row);
  if (!pane) return;
  const from = pane.scrollTop;
  const least = scrollTarget(row) ?? from;
  let to = least;
  const here = sectionOf(pane, row);
  const ahead = aheads.find((next) => sectionOf(pane, next) !== here);
  const whole = ahead ? wholeAt(pane, row, ROW_CLEAR_PX) : null;
  const want = whole && ahead ? scrollTarget(ahead) : null;
  if (whole && want !== null) {
    const cap = row.getBoundingClientRect().height + ARROW_CAP_PX;
    const lowest = Math.max(whole[0], from - cap);
    const highest = Math.min(whole[1], from + cap);
    // Only further the way the arrow goes, never back past where the row alone needs the pane.
    const toward =
      want < least
        ? Math.min(least, Math.max(want, lowest))
        : Math.max(least, Math.min(want, highest));
    if (lowest <= least && least <= highest) to = toward;
  }
  if (to !== from) moveTo(pane, to, false);
}

/** The longest a smooth move may last, whatever the distance (R146): the browser's own smooth
 * scroll took up to 431 ms on a short window. */
export const GLIDE_MAX_MS = 300;
/** The shortest a smooth move lasts, for a move of a few pixels. */
const GLIDE_MIN_MS = 120;

/** A smooth move under way in a pane: where it goes and when it must end. */
interface Glide {
  to: number;
  ends: number;
  stop: Cancel;
}
const glides = new WeakMap<HTMLElement, Glide>();

/** How long a smooth move of `distance` px lasts: longer for further, never past the cap. */
export function glideMs(distance: number): number {
  return Math.min(GLIDE_MAX_MS, Math.max(GLIDE_MIN_MS, GLIDE_MIN_MS + Math.abs(distance) * 0.5));
}

/** Ease-out: quick to start, settling into place. */
const easeOut = (t: number) => 1 - (1 - t) ** 3;

/** Puts `pane`'s scroll at `top`, at once. */
function place(pane: HTMLElement, top: number): void {
  if (typeof pane.scrollTo === "function") pane.scrollTo({ top, behavior: "instant" });
  else pane.scrollTop = top;
}

/** Glides `pane` to `top`, frame by frame, ending by `ends` (a time on `performance.now()`). */
function glide(pane: HTMLElement, top: number, ends: number): void {
  const from = pane.scrollTop;
  const start = performance.now();
  const span = Math.max(1, ends - start);
  let stop: Cancel = () => undefined;
  const step = () => {
    const t = Math.min(1, (performance.now() - start) / span);
    place(pane, t < 1 ? from + (top - from) * easeOut(t) : top);
    if (t < 1) stop = nextFrame(step);
    else if (glides.get(pane)?.to === top) glides.delete(pane);
  };
  // A last frame at the end, so the move always lands even when frames are not drawn.
  const last = after(span + 50, () => {
    if (glides.get(pane)?.to !== top) return;
    stop();
    place(pane, top);
    glides.delete(pane);
  });
  glides.set(pane, {
    to: top,
    ends,
    stop: () => {
      stop();
      last();
    },
  });
  stop = nextFrame(step);
}

/** Moves `pane` to `top`: at once, or by one eased glide (never under Reduce Motion) that lasts
 * `GLIDE_MAX_MS` at most (R146). A move asked again mid-way takes over from where the pane is and
 * keeps the first move's end, so a card refitted as it settles never moves longer than the cap. */
function moveTo(pane: HTMLElement, top: number, smooth: boolean): void {
  const running = glides.get(pane);
  running?.stop();
  glides.delete(pane);
  const now = typeof performance === "object" ? performance.now() : 0;
  if (!smooth || prefersReducedMotion()) {
    place(pane, top);
    return;
  }
  const ends = running && running.ends > now ? running.ends : now + glideMs(top - pane.scrollTop);
  if (ends - now < 16) {
    place(pane, top);
    return;
  }
  glide(pane, top, ends);
}

/** What asked for each move, as it asked: a window's tests watch it (they draw no layout). */
export const brought: { watch: ((element: HTMLElement, smooth: boolean) => void) | null } = {
  watch: null,
};

/** Brings `element` into view by the least move (`scrollTarget`). `smooth` for an opened or newly
 * lit card only; an arrow's and a resize's move is instant. */
export function bringIntoView(
  element: HTMLElement,
  { smooth = false, foot = ROW_CLEAR_PX }: { smooth?: boolean; foot?: number } = {},
): void {
  brought.watch?.(element, smooth && !prefersReducedMotion());
  const target = scrollTarget(element, foot);
  const pane = scrollerOf(element);
  if (target === null || !pane) return;
  moveTo(pane, target, smooth);
}

/** R205 (WALK-B1, W1): where a chat's pane stands as the chat arrives, so its lit card is in view:
 * its heading (`span.heading`, the top of the card's title) and its main key (`span.key`, the
 * key's foot) both inside the window, nearest the chat's newest turn (its end, `pane.end`); when
 * the two cannot fit together, the newest turn wins and the pane stands at its end. Places are in
 * the pane's content, px from its top; `above` is the room kept over the heading. */
export function arrivalTarget(
  span: { heading: number; key: number },
  pane: { seen: number; end: number },
  above: number,
  foot: number = ROW_CLEAR_PX,
): number {
  // The furthest down the pane may stand with the heading in view, and the least it must stand
  // for the key to show with room under it.
  const highest = span.heading - above;
  const lowest = span.key + foot - pane.seen;
  if (lowest > highest) return pane.end;
  return Math.max(0, Math.min(pane.end, highest));
}

/** Puts a chat that just arrived where `arrivalTarget` says for its lit card `lit` (the lit
 * frame): at once, since a page arriving does not glide. */
export function bringLitOnArrival(lit: HTMLElement): void {
  brought.watch?.(lit, false);
  const pane = scrollerOf(lit);
  if (!pane) return;
  const view = pane.getBoundingClientRect();
  const inPane = (box: DOMRect) => ({
    top: box.top - view.top + pane.scrollTop,
    bottom: box.bottom - view.top + pane.scrollTop,
  });
  const heading = lit.querySelector<HTMLElement>("h1, h2, h3, h4") ?? lit;
  const key = lit.querySelector<HTMLElement>("[data-main-key]") ?? lit;
  const to = arrivalTarget(
    {
      heading: inPane(heading.getBoundingClientRect()).top,
      key: inPane(key.getBoundingClientRect()).bottom,
    },
    {
      seen: Math.min(view.bottom, window.innerHeight) - view.top,
      end: Math.max(0, pane.scrollHeight - pane.clientHeight),
    },
    pinnedOver(pane, lit) + UNDER_LABEL_PX,
  );
  if (to !== pane.scrollTop) moveTo(pane, to, false);
}

/** Whether `element` shows whole inside its pane and the window (R205: a spoken verb acts only
 * while the lit card's main key is in view). */
export function wholeInView(element: HTMLElement): boolean {
  const box = element.getBoundingClientRect();
  const pane = scrollerOf(element);
  const view = pane?.getBoundingClientRect();
  const top = view ? Math.max(view.top, 0) : 0;
  const bottom = Math.min(view ? view.bottom : window.innerHeight, window.innerHeight);
  return box.top >= top && box.bottom <= bottom;
}

/** The room to keep under an opened card: 20 px under its light where the view can hold it with
 * that, else 12 px under its keys. */
export function cardFoot(card: HTMLElement): number {
  const pane = scrollerOf(card);
  if (!pane) return ROW_CLEAR_PX;
  const seen =
    Math.min(pane.getBoundingClientRect().bottom, window.innerHeight) -
    pane.getBoundingClientRect().top;
  const above = pinnedOver(pane, card) + UNDER_LABEL_PX;
  const box = card.getBoundingClientRect();
  return box.bottom - box.top + above + LIGHT_CLEAR_PX <= seen ? LIGHT_CLEAR_PX : ROW_CLEAR_PX;
}

/** How long an opened card is watched for its last layout. */
export const SETTLE_MS = 300;

/** R96, R121 (c): brings the opened card `find` names into view once its layout has settled: on the
 * second frame, and again each time it changes size in its first `SETTLE_MS` (its say line deciding
 * whether it takes a line of its own, a text box growing, Details opening, R141), with 12 px clear
 * under its keys. A card that already fits leaves the page where it is; one taller than the pane
 * keeps its top in view. One smooth move, capped (R146). */
export function bringOpenedIntoView(find: () => HTMLElement | null): Cancel {
  const fit = (element: HTMLElement) =>
    bringIntoView(element, { smooth: true, foot: cardFoot(element) });
  let stopWatching: Cancel = () => undefined;
  const stopFirst = nextFrame(() => {
    stopWatching = nextFrame(() => {
      const element = find();
      if (!element) return;
      fit(element);
      if (typeof ResizeObserver !== "function") return;
      const watch = new ResizeObserver(() => fit(element));
      watch.observe(element);
      const stopTimer = after(SETTLE_MS, () => watch.disconnect());
      stopWatching = () => {
        stopTimer();
        watch.disconnect();
      };
    });
  });
  return () => {
    stopFirst();
    stopWatching();
  };
}
