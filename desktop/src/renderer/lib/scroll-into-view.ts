// One rule for what scrolls into view: the least move that shows a thing whole, never to the
// middle.
import { prefersReducedMotion } from "./reduced-motion";
import { after, type Cancel, nextFrame } from "./timers";

export const UNDER_LABEL_PX = 8;
export const ROW_CLEAR_PX = 12;
export const LIGHT_CLEAR_PX = 20;

/**
 * The element that scrolls the page `element` is on: `main`, else the nearest ancestor that
 * scrolls.
 */
export function scrollerOf(element: HTMLElement): HTMLElement | null {
  for (let at = element.parentElement; at; at = at.parentElement) {
    if (at.tagName === "MAIN") return at;
    const { overflowY } = getComputedStyle(at);
    if (overflowY === "auto" || overflowY === "scroll") return at;
  }
  return null;
}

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

/** Where the pane's scroll must stand for `element` to show whole, `foot` px clear under it and
 * nothing pinned over it; null when it already does. A scroll under way doesn't change the answer.
 * */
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

/** The most one arrow press may move the pane past the height of the row it lands on. */
export const ARROW_CAP_PX = 24;

function sectionOf(pane: HTMLElement, element: HTMLElement): HTMLElement | null {
  let section: HTMLElement | null = null;
  for (const label of pane.querySelectorAll<HTMLElement>("[data-section-label]")) {
    const parent = label.parentElement;
    if (!parent || label.contains(element) || !parent.contains(element)) continue;
    if (!section || section.contains(parent)) section = parent;
  }
  return section;
}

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

/** An arrow's move onto `row`: the least move that shows it whole, at most its height plus
 * `ARROW_CAP_PX`, leaning toward the next row (`aheads`) across a pinned label. Instant. */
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
    const toward =
      want < least
        ? Math.min(least, Math.max(want, lowest))
        : Math.max(least, Math.min(want, highest));
    if (lowest <= least && least <= highest) to = toward;
  }
  if (to !== from) jumpTo(pane, to);
}

/** The longest a smooth move may last; the browser's own smooth scroll took up to 431 ms. */
export const GLIDE_MAX_MS = 300;
const GLIDE_MIN_MS = 120;

interface Glide {
  to: number;
  ends: number;
  stop: Cancel;
}
const glides = new WeakMap<HTMLElement, Glide>();

export function glideMs(distance: number): number {
  return Math.min(GLIDE_MAX_MS, Math.max(GLIDE_MIN_MS, GLIDE_MIN_MS + Math.abs(distance) * 0.5));
}

const easeOut = (t: number) => 1 - (1 - t) ** 3;

function place(pane: HTMLElement, top: number): void {
  if (typeof pane.scrollTo === "function") pane.scrollTo({ top, behavior: "instant" });
  else pane.scrollTop = top;
}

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
  // Frames stop while the window isn't drawn, so a last timer always lands the move.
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

function stopGlide(pane: HTMLElement): Glide | undefined {
  const running = glides.get(pane);
  running?.stop();
  glides.delete(pane);
  return running;
}

function jumpTo(pane: HTMLElement, top: number): void {
  stopGlide(pane);
  place(pane, top);
}

/** Glides the pane to `top`; a glide already running turns to it and keeps its end time. */
function glideTo(pane: HTMLElement, top: number): void {
  const running = stopGlide(pane);
  const now = typeof performance === "object" ? performance.now() : 0;
  if (prefersReducedMotion()) {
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

export const brought: { watch: ((element: HTMLElement, smooth: boolean) => void) | null } = {
  watch: null,
};

/** Brings `element` into view by the least move; `smooth` only for an opened or newly lit card. */
export function bringIntoView(
  element: HTMLElement,
  { smooth = false, foot = ROW_CLEAR_PX }: { smooth?: boolean; foot?: number } = {},
): void {
  brought.watch?.(element, smooth && !prefersReducedMotion());
  const target = scrollTarget(element, foot);
  const pane = scrollerOf(element);
  if (target === null || !pane) return;
  if (smooth) glideTo(pane, target);
  else jumpTo(pane, target);
}

/** Where a chat's pane stands as it arrives: the lit card's edge and main key in view, nearest
 * the newest turn, which wins when both can't fit. Places are px from the content's top. */
export function arrivalTarget(
  span: { heading: number; key: number },
  pane: { seen: number; end: number },
  above: number,
  foot: number = ROW_CLEAR_PX,
): number {
  const highest = span.heading - above;
  const lowest = span.key + foot - pane.seen;
  if (lowest > highest) return pane.end;
  return Math.max(0, Math.min(pane.end, highest));
}

/** Over a chat's first message there are only its title and its day: opened that near its start, it
 * shows them too, whole, as long as the card's own key is in sight with them. */
const CHAT_HEAD_PX = 150;

/** Puts a chat that just arrived where `arrivalTarget` says for its lit card, at once. */
export function bringLitOnArrival(lit: HTMLElement): void {
  brought.watch?.(lit, false);
  const pane = scrollerOf(lit);
  if (!pane) return;
  const view = pane.getBoundingClientRect();
  const inPane = (box: DOMRect) => ({
    top: box.top - view.top + pane.scrollTop,
    bottom: box.bottom - view.top + pane.scrollTop,
  });
  const key = lit.querySelector<HTMLElement>("[data-main-key]") ?? lit;
  const under = inPane(key.getBoundingClientRect()).bottom;
  const seen = Math.min(view.bottom, window.innerHeight) - view.top;
  // From what was asked, where that and the card's key both show; else from the card's own edge.
  // Never a slice through its head, nor of the words over it.
  const asked = lit.closest("article[data-message]")?.previousElementSibling;
  const askedBox = asked?.getBoundingClientRect();
  const askedAt = askedBox?.height ? inPane(askedBox).top : null;
  const fits = askedAt !== null && under + ROW_CLEAR_PX - (askedAt - ROW_CLEAR_PX) <= seen;
  const from = fits ? askedAt : inPane(lit.getBoundingClientRect()).top;
  const fromTop = from < CHAT_HEAD_PX && under + ROW_CLEAR_PX <= seen;
  const to = arrivalTarget(
    {
      heading: fromTop ? 0 : from,
      key: under,
    },
    {
      seen,
      end: Math.max(0, pane.scrollHeight - pane.clientHeight),
    },
    pinnedOver(pane, lit) + ROW_CLEAR_PX,
  );
  if (to !== pane.scrollTop) jumpTo(pane, to);
}

export function wholeInView(element: HTMLElement): boolean {
  const box = element.getBoundingClientRect();
  const pane = scrollerOf(element);
  const view = pane?.getBoundingClientRect();
  const top = view ? Math.max(view.top, 0) : 0;
  const bottom = Math.min(view ? view.bottom : window.innerHeight, window.innerHeight);
  return box.top >= top && box.bottom <= bottom;
}

/** The room under an opened card: 20 px under its light where the view can hold it, else 12 px
 * under its keys. */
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

/** Brings the opened card `find` names into view once its layout settles: on the second frame, and
 * again on each resize within `SETTLE_MS`. One capped smooth move; a card that fits stays put. */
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
