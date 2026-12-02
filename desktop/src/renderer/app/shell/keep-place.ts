// Where focus and the scroll go as the window moves between pages (RULINGS-R5-VERDICT Rule C.1,
// C.2, C.6; Akash's ruling 2 as FABLE-CRITERIA item 3 sets it out, R1 to R7).
// - A page you open starts at its top, and a page you come back to at the scroll it was left at:
//   keep-place names the start as the page changes, and
//   `lib/starting-scroll.ts` puts `main` there as the page is first drawn, before the paint and
//   before the page's own scroll calls. A move inside a page that keeps its place
//   (`KEEPS_ITS_PLACE`: a receipt opened in What Atlas did) starts nothing. The record a come-back
//   gives back (a meeting) is then made whole by the least move.
// - A page arrives with focus on `main` itself (no ring), so the first Tab enters the page, not the
//   rail, and the first ArrowDown enters its list. A page that puts focus somewhere itself as it
//   shows (a chat's composer, a card a notice opened) keeps it, and so does focus the user moved
//   while the page drew (a rail key, a menu): the arrival and the return take focus only from
//   what held it as the page changed, from nowhere, or from main.
// - Coming back to a page (⌘[, a swipe, Escape up a crumb, a crumb pressed) puts focus back on the
//   row that was left, and the page's scroll with it. Made with a key (Escape up a crumb, ⌘[, ⌘]),
//   the row is shown, the window keyboard-led from that step; with no key in a window the keyboard
//   did not lead (a swipe, a crumb or Back pressed by pointer), the row becomes its list's stop and
//   focus rests on the list, or on main when the row has no list. A row is known by its list key,
//   main's `listKey` (`components/long-list.tsx`), the key a long
//   list keeps the reader's place by (`KeepsPlace`), so after the merge both read one attribute;
//   a row with none is known by its name, then by its place.
// - Coming back up a crumb that names a record (a meeting's crumb names Calendar with the meeting's
//   id) with no row noted: the record's keyed row, focused on its first key (D-b5). Back by
//   history (⌘[, Back in the menu) takes the record of the page it leaves, so a meeting opened by
//   pointer comes back lit; forward (⌘]) never takes one.
// - A page with no row: ArrowDown from rest lands on its one act (`data-page-act`).
// - A reading page (R135: an open document, marked `data-reading`) is the exception to both: it
//   arrives with focus on the element that scrolls it (main, else the child of main that scrolls),
//   and the arrows scroll the text, from rest too; nothing is entered by an arrow, its ask box is
//   reached by Tab.
import { atom, type ReadableAtom } from "nanostores";
import { type RefObject, useEffect, useRef } from "react";
import type { NavState } from "./nav-stack";
import { KEEPS_ITS_PLACE, TAKEOVERS } from "./nav";
import { atRest, overlaid, setRovingStop } from "../../components/use-roving-list";
import { showFocus } from "../../lib/keyboard-focus";
import { after, type Cancel, nextFrame } from "../../lib/timers";
import { bringIntoView, scrollerOf } from "../../lib/scroll-into-view";
import { keepWhole, startAt } from "../../lib/starting-scroll";

interface Place {
  key: string | null;
  name: string | null;
  at: number;
  /** main's scroll as it was left; null when only the record is known (brought into view). */
  top: number | null;
}

/** The place each page was left at, by section and the record it showed. */
const places = new Map<string, Place>();
/** The page the next arrival comes back to, set by the move that comes back. */
let returning: string | null = null;
/** The move now running is a come-back the user made with a key (`comeBackByKey`). */
let byKey = false;
/** What held focus as the page last changed (each arrival notes it), for `focusFree`; nothing
 * before the first change. */
let heldAtChange: Element | null = null;

/** While a page is being come back to: the list key of the row it was left on, so a list that
 * folds its rows away (Home's "N more today") opens its fold when that row is behind it, and the row
 * takes focus back (Rule C.6); "" when that row has no list key. A page's own arrival focus (a day
 * one's first start, exception 9) leaves focus to keep-place while it is set, as Rule C.6 wins
 * over exception 9 on a come-back. Null otherwise: the one come-back signal. */
export const $comingBackTo = atom<string | null>(null);

const pageOf = (state: Pick<NavState, "section" | "id">) => `${state.section}:${state.id ?? ""}`;

/** main's scroll as the window left each page, by its page and by its section (R5). */
const scrollsLeft = new Map<string, number>();

function noteScroll(left: NavState, top: number): void {
  scrollsLeft.set(pageOf(left), top);
  scrollsLeft.set(left.section, top);
}

/** Where a come-back puts main: the scroll `page` was left at; with none noted for it, its
 * section's last; else 0. */
const scrollLeft = (page: Pick<NavState, "section" | "id">) =>
  scrollsLeft.get(pageOf(page)) ?? scrollsLeft.get(page.section) ?? 0;

/** Runs `move`, a come-back the user made with a key (Escape up a crumb; Command-[ or Command-],
 * the menu's Back and Forward): the row left takes focus back lit, the window keyboard-led from
 * that step (DESIGN-ROUND-START-TILES 10.8). Its callers name it; a swipe or a pointer press never
 * does. A pointer press before the row is drawn makes it a pointer come-back. */
export function comeBackByKey(move: () => void): void {
  byKey = true;
  move();
  byKey = false;
}

/** Runs `move`, a return to `state`'s page: arriving there, its row and scroll come back. The
 * return is over with the move, so a move that stays on the page (Escape up Settings' crumb from
 * a section a level down) leaves no come-back for a later arrival, a later window's included. */
export function comingBack(state: Pick<NavState, "section" | "id">, move: () => void): void {
  returning = pageOf(state);
  try {
    move();
  } finally {
    returning = null;
  }
}

/** On a reading page (R135), the element that scrolls its text, with `tabindex="-1"` so it takes
 * focus with no ring: `main` when main scrolls the document, else the child of main that does;
 * null on any other page. */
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

/** Notes where `main` stands as the window leaves `left`: the row the keyboard was on last. */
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

/** The row `place` names, as the page now draws it: by its key, then its name; by its place in
 * the list only for a row that had neither. A row now sitting at the old place is never the row
 * that was left: when that row is no longer listed, the page's own arrival takes focus if it is
 * still free (A-KEYS-8 ruling 4). */
function find(main: HTMLElement, place: Place): HTMLElement | undefined {
  const rows = rowsOf(main);
  if (place.key) {
    const keyed = main.querySelector<HTMLElement>(`[data-list-key="${CSS.escape(place.key)}"]`);
    // A keyed record that is not an arrow row (a Calendar meeting) takes focus on its first key.
    const row = keyed?.matches("[data-roving]")
      ? keyed
      : (keyed?.querySelector<HTMLElement>("[data-roving]") ??
        keyed?.querySelector<HTMLElement>("button:not(:disabled), a[href], [tabindex]"));
    if (row) return row;
  }
  const named = rows.find((row) => place.name !== null && nameOf(row) === place.name);
  return named ?? (!place.key && !place.name ? rows[place.at] : undefined);
}

/** The place the page now arriving was left on, while keep-place watches for it. */
let leftOn: Place | undefined;

/** Whether the row the page was left on is drawn in `within`, while it is being come back to: a
 * page whose own arrival takes focus (exception 9) takes it, by the rule, only once its rows have
 * drawn without that row. */
export function rowLeftDrawn(within: HTMLElement): boolean {
  return !!leftOn && find(within, leftOn) !== undefined;
}

/** The window is led by the keyboard (`lib/keyboard-focus.ts`: Tab, the arrows, Home or End since
 * the last pointer press). */
const keyboardLed = () => document.documentElement.dataset.keyboard !== undefined;

/** How long a returning page is watched for its row to be drawn (a read landing). */
const FIND_MS = 2000;

/** Focus on arrival and on coming back, for the window's `main`. */
export function useKeepPlace(
  main: RefObject<HTMLElement | null>,
  $nav: ReadableAtom<NavState>,
): void {
  const last = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const element = main.current;
    if (!element) return;
    // The row the keyboard was on last in this page, kept while focus goes to the rail or a menu.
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
      // A move within one page (a receipt opened, a tab picked) is not an arrival. The page opened
      // again (its rail entry pressed while it shows) takes focus as an arrival does when focus is
      // outside it, so the arrows work in the page, not the rail. A page learning what it is on (a
      // new chat its id, `settle`) is no move either: the visit is the same.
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
      // Back and forward by history come back to a page; so does a crumb (`comingBack`). A page
      // opened (`opened` moves) empties what was ahead too, and is no come-back, even to the page
      // that was ahead.
      const byHistory =
        next.opened === old.opened &&
        (next.history.length < old.history.length || next.forward.length < old.forward.length);
      const back = byHistory || returning === pageOf(next);
      returning = null;
      const within = next.section === old.section && KEEPS_ITS_PLACE.includes(next.section);
      // Up a crumb that names the record left (a meeting's crumb names Calendar with the
      // meeting's id), the row keyed by that record is the place, when none was noted (D-b5).
      // Back by history names it by the page left (a meeting opened by its "Open the meeting" key,
      // which is no row: Command-[ gives the meeting back as Escape does). Forward never does: the
      // page left was not opened from the visit it goes forward to.
      const backByHistory = next.history.length < old.history.length;
      const record = next.id ?? (backByHistory ? old.id : null);
      const place = back
        ? (places.get(pageOf(next)) ??
          (record ? { key: record, name: null, at: -1, top: null } : undefined))
        : undefined;
      // Where main starts as the page is first drawn (`lib/starting-scroll.ts`): a page opened, at
      // its top (R1); a come-back, at the page's scroll left (R5), which a noted row's scroll is
      // too (Rule C.6), so its first frame is already there and a row gone still gets it. A move
      // inside a page that keeps its place starts nothing.
      // Up a crumb into the section this page was opened from (a meeting's, to Calendar), the page
      // come back to is the one it was opened from, not an earlier visit to the crumb's own page.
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

/** What held focus as the user's own press (a key, a click, a word) began a wait: the note a wait
 * that is not a page's arrival takes, at that press. */
export interface PressNote {
  readonly held: Element | null;
}

/** Notes what holds focus now, as the user's press begins a wait. */
export function notePress(): PressNote {
  return { held: document.activeElement };
}

/** The one rule for taking focus after a wait (a read landing, a frame, a timer): only from
 * nothing, the body, `main`, or what held focus as the wait began. Focus moved since, by the user
 * (a rail key, a menu, a dialog) or by the page as it showed, is where they put it and is never
 * taken (Rule C.1). Two notes, one per kind of wait:
 * - a page's arrival (no `press`): what held focus as the page changed, while it sits outside the
 *   page; before the first page change, only nothing, the body or `main`;
 * - a wait the user's own press began: what held focus at that press (`notePress`), wherever it
 *   is, since that press asked for the move. */
export function focusFree(main: HTMLElement | null, press?: PressNote): boolean {
  const active = document.activeElement;
  if (!active || active === document.body || active === main) return true;
  if (press) return active === press.held;
  return !!main && active === heldAtChange && !main.contains(active);
}

/** Focus a press asks for on what it opens (a box drawn by that press), given once and by the
 * rule: `press` notes what holds focus as the user's press begins the wait; `take`, a ref callback,
 * puts focus on what that press opened when it is drawn, never again when it is drawn anew. Kept
 * for a component's life (`useState(() => new FocusForPress())`). */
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

/** A screen's first key takes focus once, as the screen shows (a takeover: Welcome, Signed out,
 * the Plan's screen), and never again when its keys are drawn anew after a press or a read; a key
 * first drawn after a read takes it only by the rule (`focusFree`). The ref callback it gives is
 * kept for the screen's life (`useState(focusOnShow)`). */
export function focusOnShow(): (target: HTMLElement | null) => void {
  let given = false;
  return (target) => {
    if (!target || given) return;
    given = true;
    if (focusFree(target.closest("main"))) target.focus({ preventScroll: true });
  };
}

/** Once the arriving page has drawn: its row back (when coming back to it), else `main`. */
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
  // Made with a key, until a pointer press before the row is drawn makes it a pointer come-back.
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
  // While the page is watched, only the row that was left takes focus back (Rule C.6), however
  // late it draws.
  leftOn = place;
  const restore = () => {
    if (done || !place) return false;
    const row = find(main, place);
    if (!row) return false;
    if (!free()) {
      stop();
      return true;
    }
    // Focus goes on a thing that acts only when the window shows it (10.8): by a key, the row,
    // shown; led by the keyboard already, the row; else the row is its list's stop and focus rests
    // on the list (no list: on main), so the next Tab or walking key lands on it.
    if (shown) showFocus(row);
    else if (keyboardLed()) row.focus({ preventScroll: true });
    else {
      const list = setRovingStop(row);
      if (list && !list.hasAttribute("tabindex")) list.tabIndex = -1;
      (list ?? main).focus({ preventScroll: true });
    }
    if (place.top === null) keepWhole(row);
    else main.scrollTop = place.top;
    // A row that took focus itself (shown) is never off the pane: the app's least move brings it
    // into view, and wins over the old scroll place where they differ (A-KEYS-16 ruling 1). The
    // record given back is made whole the same way over the scroll left (R5, R6).
    if (place.top === null || document.activeElement === row) bringIntoView(row);
    stop();
    return true;
  };
  stopFrame = nextFrame(() => {
    if (done) return;
    // A page that put focus somewhere itself as it showed keeps it. A reading page's focus rests
    // on what scrolls it (R135).
    if (free() && !overlaid()) (readingScroller(main) ?? main).focus({ preventScroll: true });
    if (!place || restore()) return;
    watch = new MutationObserver(() => void restore());
    watch.observe(main, { childList: true, subtree: true });
    stopTimer = after(FIND_MS, stop);
  });
  return stop;
}

/** ArrowDown from rest on a page with no row lands on its one act: Calendar's Connect, What Atlas
 * knows' field, a meeting's ask box (Rule C.2). */
export function usePageAct(main: RefObject<HTMLElement | null>): void {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.key !== "ArrowDown") return;
      if (event.metaKey || event.ctrlKey || event.altKey || !atRest() || overlaid()) return;
      const element = main.current;
      // A reading page has no act an arrow enters (R135): its arrows scroll.
      if (!element || rowsOf(element).length > 0 || readingScroller(element)) return;
      const act = element.querySelector<HTMLElement>("[data-page-act]");
      const target = act?.matches("input, textarea, button, a, [tabindex]")
        ? act
        : (act?.querySelector<HTMLElement>("input, textarea") ??
          act?.querySelector<HTMLElement>("button, a, [tabindex]"));
      if (!target) return;
      event.preventDefault();
      target.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [main]);
}

/** On a reading page (R135) ArrowDown and ArrowUp scroll the text, as Space and Page Down do: with
 * focus nowhere (after a field gave it up on Escape) or on main while a child scrolls the text,
 * the arrow puts focus on that scroller, with no ring, and scrolls it one step. Focus already on the
 * scroller is left to the browser's own arrow scroll. */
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
