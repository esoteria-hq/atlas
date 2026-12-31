// Where focus and the scroll go as the window moves between pages.
import { atom, type ReadableAtom } from "nanostores";
import { type RefObject, useEffect, useRef } from "react";
import type { NavState } from "../../lib/nav-stack";
import { KEEPS_ITS_PLACE, TAKEOVERS } from "./nav";
import { atRest, overlaid, setRovingStop } from "../../components/use-roving-list";
import { showFocus } from "../../lib/keyboard-focus";
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { bringIntoView, scrollerOf } from "../../lib/scroll-into-view";
import { keepWhole, startAt } from "../../lib/starting-scroll";
import { $boxesWaiting, openBox } from "../../store/atlas-box";

interface Place {
  key: string | null;
  name: string | null;
  at: number;
  top: number | null;
}

const places = new Map<string, Place>();
let returning: string | null = null;
let byKey = false;
let heldAtChange: Element | null = null;

export const $comingBackTo = atom<string | null>(null);

const pageOf = (state: Pick<NavState, "section" | "id">) => `${state.section}:${state.id ?? ""}`;

const scrollsLeft = new Map<string, number>();

function noteScroll(left: NavState, top: number): void {
  scrollsLeft.set(pageOf(left), top);
  scrollsLeft.set(left.section, top);
}

const scrollLeft = (page: Pick<NavState, "section" | "id">) =>
  scrollsLeft.get(pageOf(page)) ?? scrollsLeft.get(page.section) ?? 0;

/** Runs `move` as a come-back the user made with a key: the row left takes focus back, shown. */
export function comeBackByKey(move: () => void): void {
  byKey = true;
  move();
  byKey = false;
}

/** Runs `move`, a return to `state`'s page; the return ends with the move. */
export function comingBack(state: Pick<NavState, "section" | "id">, move: () => void): void {
  returning = pageOf(state);
  try {
    move();
  } finally {
    returning = null;
  }
}

/**
 * On a reading page, the element that scrolls its text, given `tabindex="-1"`; null on any other
 * page.
 */
export function readingScroller(main: HTMLElement): HTMLElement | null {
  const reading = main.querySelector<HTMLElement>("[data-reading]");
  if (!reading) return null;
  const scroller = scrollerOf(reading) ?? main;
  if (scroller !== main && !scroller.hasAttribute("tabindex")) scroller.tabIndex = -1;
  return scroller;
}

/** How far one arrow scrolls a reading page: the browser's own arrow step. */
const ARROW_STEP_PX = 40;

const rowsOf = (main: HTMLElement) =>
  [...main.querySelectorAll<HTMLElement>("[data-roving]")].filter(
    (row) => !row.closest("[hidden], [inert]"),
  );

const nameOf = (row: HTMLElement) =>
  (row.getAttribute("aria-label") ?? row.textContent ?? "").trim() || null;

function note(left: NavState, main: HTMLElement, last: HTMLElement | null): void {
  const rows = rowsOf(main);
  const row = last && main.contains(last) ? last : null;
  if (!row) {
    places.delete(pageOf(left));
    return;
  }
  places.set(pageOf(left), {
    key: row.closest<HTMLElement>("[data-list-key]")?.dataset.listKey ?? null,
    name: nameOf(row),
    at: rows.indexOf(row),
    top: main.scrollTop,
  });
}

function find(main: HTMLElement, place: Place): HTMLElement | undefined {
  const rows = rowsOf(main);
  if (place.key) {
    const keyed = main.querySelector<HTMLElement>(`[data-list-key="${CSS.escape(place.key)}"]`);
    const row = keyed?.matches("[data-roving]")
      ? keyed
      : (keyed?.querySelector<HTMLElement>("[data-roving]") ??
        keyed?.querySelector<HTMLElement>("button:not(:disabled), a[href], [tabindex]"));
    if (row) return row;
  }
  const named = rows.find((row) => place.name !== null && nameOf(row) === place.name);
  return named ?? (!place.key && !place.name ? rows[place.at] : undefined);
}

let leftOn: Place | undefined;

export function rowLeftDrawn(within: HTMLElement): boolean {
  return !!leftOn && find(within, leftOn) !== undefined;
}

const keyboardLed = () => document.documentElement.dataset.keyboard !== undefined;

/** How long a page come back to looks for the row it was left on, as the row may draw late. */
export const FIND_MS = 2000;

export function useKeepPlace(
  main: RefObject<HTMLElement | null>,
  $nav: ReadableAtom<NavState>,
): void {
  const last = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const element = main.current;
    if (!element) return;
    const onFocus = (event: FocusEvent) => {
      const row =
        event.target instanceof HTMLElement
          ? event.target.closest<HTMLElement>("[data-roving]")
          : null;
      if (row && element.contains(row)) last.current = row;
    };
    element.addEventListener("focusin", onFocus);
    let stopWatching: Cancel = () => undefined;
    const stopNav = $nav.listen((next, old) => {
      if (!old) return;
      if (next.visit === old.visit || (next.section === old.section && next.id === old.id)) {
        if (next.opened !== old.opened) {
          stopWatching();
          stopWatching = arrive(element, next, undefined);
        }
        return;
      }
      note(old, element, last.current);
      noteScroll(old, element.scrollTop);
      last.current = null;
      const byHistory =
        next.opened === old.opened &&
        (next.history.length < old.history.length || next.forward.length < old.forward.length);
      const back = byHistory || returning === pageOf(next);
      returning = null;
      const within = next.section === old.section && KEEPS_ITS_PLACE.includes(next.section);
      const backByHistory = next.history.length < old.history.length;
      const record = next.id ?? (backByHistory ? old.id : null);
      const place = back
        ? (places.get(pageOf(next)) ??
          (record ? { key: record, name: null, at: -1, top: null } : undefined))
        : undefined;
      const from = old.history.at(-1);
      const left = !byHistory && from?.section === next.section ? from : next;
      startAt(next.visit, within ? null : back ? scrollLeft(left) : 0);
      stopWatching();
      $comingBackTo.set(place ? (place.key ?? "") : null);
      stopWatching = arrive(element, next, place, byKey);
    });
    return () => {
      element.removeEventListener("focusin", onFocus);
      stopNav();
      stopWatching();
    };
  }, [main, $nav]);
}

export interface PressNote {
  readonly held: Element | null;
}

export function notePress(): PressNote {
  return { held: document.activeElement };
}

/** Whether a wait may take focus: only from nothing, the body, `main`, or what held focus as the
 * wait began (the page change, or `press`). Focus the user or the page moved since is never taken.
 * */
export function focusFree(main: HTMLElement | null, press?: PressNote): boolean {
  const active = document.activeElement;
  if (!active || active === document.body || active === main) return true;
  if (press) return active === press.held;
  return !!main && active === heldAtChange && !main.contains(active);
}

/** Focus a press asks for on what it opens, given once: never again when it is drawn anew. */
export class FocusForPress {
  private note: PressNote | null = null;

  press(): void {
    this.note = notePress();
  }

  readonly take = (target: HTMLElement | null): void => {
    const note = this.note;
    if (!target || !note) return;
    this.note = null;
    if (focusFree(target.closest("main"), note)) target.focus();
  };
}

/**
 * A screen's first key takes focus once as the screen shows; keep the ref callback for its life.
 */
export function focusOnShow(): (target: HTMLElement | null) => void {
  let given = false;
  return (target) => {
    if (!target || given) return;
    given = true;
    if (focusFree(target.closest("main"))) target.focus({ preventScroll: true });
  };
}

function arrive(
  main: HTMLElement,
  next: NavState,
  place: Place | undefined,
  keyed = false,
): Cancel {
  if (TAKEOVERS.includes(next.section)) return () => undefined;
  let done = false;
  let watch: MutationObserver | null = null;
  let stopTimer: Cancel = () => undefined;
  let stopFrame: Cancel = () => undefined;
  let shown = keyed && !!place;
  const pointer = () => {
    shown = false;
  };
  if (shown) window.addEventListener("pointerdown", pointer, true);
  const stop = () => {
    done = true;
    window.removeEventListener("pointerdown", pointer, true);
    leftOn = undefined;
    $comingBackTo.set(null);
    stopFrame();
    watch?.disconnect();
    stopTimer();
  };
  heldAtChange = document.activeElement;
  const free = () => focusFree(main);
  leftOn = place;
  const restore = () => {
    if (done || !place) return false;
    const row = find(main, place);
    if (!row) return false;
    if (!free()) {
      stop();
      return true;
    }
    if (shown) showFocus(row);
    else if (keyboardLed()) row.focus({ preventScroll: true });
    else {
      const list = setRovingStop(row);
      if (list && !list.hasAttribute("tabindex")) list.tabIndex = -1;
      (list ?? main).focus({ preventScroll: true });
    }
    if (place.top === null) keepWhole(row);
    else main.scrollTop = place.top;
    if (place.top === null || document.activeElement === row) bringIntoView(row);
    stop();
    return true;
  };
  stopFrame = nextFrame(() => {
    if (done) return;
    if (free() && !overlaid()) (readingScroller(main) ?? main).focus({ preventScroll: true });
    if (!place || restore()) return;
    watch = new MutationObserver(() => void restore());
    watch.observe(main, { childList: true, subtree: true });
    stopTimer = after(FIND_MS, stop);
  });
  return stop;
}

export function usePageAct(main: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.key !== "ArrowDown") return;
      if (event.metaKey || event.ctrlKey || event.altKey || !atRest() || overlaid()) return;
      const element = main.current;
      if (!element || rowsOf(element).length > 0 || readingScroller(element)) return;
      const act = element.querySelector<HTMLElement>("[data-page-act]");
      const target = act?.matches("input, textarea, button, a, [tabindex]")
        ? act
        : (act?.querySelector<HTMLElement>("input, textarea") ??
          act?.querySelector<HTMLElement>("button, a, [tabindex]"));
      if (!target) {
        // A page with nothing on it to go to has its box, put away until it is reached for.
        if ($boxesWaiting.get() === 0) return;
        event.preventDefault();
        openBox();
        return;
      }
      event.preventDefault();
      target.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [main]);
}

export function useReadingArrows(main: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || (event.key !== "ArrowDown" && event.key !== "ArrowUp")) return;
      if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey || overlaid()) return;
      const element = main.current;
      const scroller = element ? readingScroller(element) : null;
      const active = document.activeElement;
      if (!scroller || active === scroller) return;
      if (active && active !== document.body && active !== element) return;
      event.preventDefault();
      scroller.focus({ preventScroll: true });
      scroller.scrollTop += event.key === "ArrowDown" ? ARROW_STEP_PX : -ARROW_STEP_PX;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [main]);
}
