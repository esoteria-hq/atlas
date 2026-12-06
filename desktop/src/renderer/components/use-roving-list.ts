// A list the keyboard walks (HIG focus-and-selection, keyboards, lists-and-tables; Apple audit item
// 10): Tab reaches the list once, on one row, and the arrows move within it.
// ArrowUp and ArrowDown go row to row, Home and End to the ends; Return opens the row (a row that
// is a button opens itself; `onOpen` is for one that isn't, and none means Return does nothing);
// with `typeSelect`, typing a name's first letters goes to it. Rows are the elements marked
// `data-roving` anywhere inside the list, so one list can span days or sections. A disabled or
// hidden row is skipped. The focus ring is the window's own :focus-visible, so a mouse never
// sees it. Escape is the window's (Rule B): a row keeps its place. REDESIGN-R5 3.3 adds: with `fromRest`, ArrowDown with nothing focused enters the list
// (at the lit card when one is a stop, else the first); with `columns`, a grid's ←/→ go tile to
// tile and ↓/↑ to the nearest tile on the next or previous line.
import { type FocusEvent, type KeyboardEvent, useEffect, useRef } from "react";
import { arrowIntoView } from "../lib/scroll-into-view";
import { LIT_CARD } from "./lit-card";

/** The attribute that makes an element one of the list's rows. */
export const ROVING_ROW = { "data-roving": "" } as const;

/** How long typed letters keep adding to one search, as Finder's type-select does. */
const TYPE_SELECT_MS = 700;

export interface RovingOptions {
  /** Return on a row that isn't a button; without it Return does nothing there. */
  onOpen?: (row: HTMLElement) => void;
  /** Typing letters goes to the next row whose words start with them. */
  typeSelect?: boolean;
  /** ArrowDown with nothing focused (the page at rest) enters the list; ArrowUp then returns to
   * the stop last focused, and does nothing before one ever was. */
  fromRest?: boolean;
  /** A grid: ←/→ go to the previous and next stop, ↓/↑ to the nearest stop on the next or
   * previous visual line. */
  columns?: boolean;
  /** Rows in the page's order, not by where they sit on screen: a page in columns side by side
   * walks one column to its end, then the next, never back and forth between them. */
  inPageOrder?: boolean;
}

/** Rows whose tops differ by more than this sit on different lines of a grid. */
const SAME_LINE_PX = 4;

/** The stop on the next (`dir` 1) or previous (-1) visual line nearest `from` across. */
function lineStep(rows: HTMLElement[], from: HTMLElement, dir: 1 | -1): HTMLElement | undefined {
  const at = from.getBoundingClientRect();
  const lines = rows
    .map((row) => ({ row, box: row.getBoundingClientRect() }))
    .filter(({ box }) => (dir === 1 ? box.top - at.top : at.top - box.top) > SAME_LINE_PX);
  if (!lines.length) return undefined;
  const nearestTop =
    dir === 1
      ? Math.min(...lines.map(({ box }) => box.top))
      : Math.max(...lines.map(({ box }) => box.top));
  return lines
    .filter(({ box }) => Math.abs(box.top - nearestTop) <= SAME_LINE_PX)
    .sort((a, b) => Math.abs(a.box.left - at.left) - Math.abs(b.box.left - at.left))[0]?.row;
}

/** Whether something holds the window over the page: a dialog, the command menu, a takeover. */
export const overlaid = () => document.querySelector('[role="dialog"],[data-takeover]') !== null;

/** Nothing has focus: the page at rest. */
export function atRest(): boolean {
  const active = document.activeElement;
  return !active || active === document.body || active.tagName === "MAIN";
}

function rowsIn(list: HTMLElement): HTMLElement[] {
  return [...list.querySelectorAll("[data-roving]")].filter(
    (row): row is HTMLElement =>
      row instanceof HTMLElement &&
      !("disabled" in row && row.disabled === true) &&
      row.getAttribute("aria-disabled") !== "true" &&
      !row.closest("[hidden], [inert]"),
  );
}

/** The list's rows in the order they sit on screen: a long list (`long-list.tsx`) places the rows
 * it draws where they belong, which can be out of order in the page for a moment as it scrolls. */
export function rovingRows(list: HTMLElement): HTMLElement[] {
  const rows = rowsIn(list);
  const tops = new Map(rows.map((row) => [row, row.getBoundingClientRect().top]));
  return rows.sort((a, b) => (tops.get(a) ?? 0) - (tops.get(b) ?? 0));
}

/** The words a row is found by: its `data-roving-words` (a person's name), its label, else its
 * text. */
function wordsOf(row: HTMLElement): string {
  return (row.dataset.rovingWords ?? row.getAttribute("aria-label") ?? row.textContent ?? "")
    .trim()
    .toLowerCase();
}

/** The keys that move between rows. */
const STEPS = new Set(["ArrowDown", "ArrowUp", "Home", "End"]);

/** The keys that walk the window (`lib/keyboard-focus.ts`, less Tab). */
const WALKS = new Set(["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"]);

/** `target` is the list itself, or an element inside it that holds rows of it (not a row, nor in
 * one), such as a gallery's own list among the page's rows. */
const holdsRows = (list: HTMLElement, target: HTMLElement) =>
  target === list ||
  (list.contains(target) &&
    !target.closest("[data-roving]") &&
    target.querySelector("[data-roving]") !== null);

/** The row a step key moves to from row `at`. */
function stepTo(key: string, rows: HTMLElement[], at: number): HTMLElement | undefined {
  if (key === "ArrowDown") return rows[Math.min(at + 1, rows.length - 1)];
  if (key === "ArrowUp") return rows[Math.max(at - 1, 0)];
  if (key === "Home") return rows[0];
  return rows[rows.length - 1];
}

/** The row typed letters go to from row `at`: a letter again walks the rows starting with it;
 * more letters narrow from where focus is. */
function typeSelected(rows: HTMLElement[], at: number, words: string): HTMLElement | undefined {
  const repeat = words.length > 1 && [...words].every((c) => c === words[0]);
  const find = repeat ? words.charAt(0) : words;
  const from = words.length === 1 || repeat ? at + 1 : at;
  const order = [...rows.slice(from), ...rows.slice(0, from)];
  return order.find((row) => wordsOf(row).startsWith(find));
}

/** Exactly one row takes Tab: the one last focused, else the first; returns that row. */
function oneTabStop(list: HTMLElement, last: HTMLElement | null): HTMLElement | null {
  const rows = rowsIn(list);
  // Never the first by default when the list marks its chosen row (Settings' section, Rule C.4).
  const current = last && rows.includes(last) ? last : (chosen(rows) ?? rows[0] ?? null);
  for (const row of list.querySelectorAll("[data-roving]")) {
    if (!(row instanceof HTMLElement)) continue;
    const tabIndex = row === current ? 0 : -1;
    // A section's tabIndex reads -1 with no attribute, yet it can't take focus without one.
    if (row.tabIndex !== tabIndex || !row.hasAttribute("tabindex")) row.tabIndex = tabIndex;
  }
  return current;
}

/** The row a list marks as the one chosen (`aria-current`), if any. */
const chosen = (rows: HTMLElement[]) =>
  rows.find((row) => row.getAttribute("aria-current") === "page");

/** The page's search field above a list (`SearchField`'s box), if there is one. */
function searchAbove(list: HTMLElement): HTMLElement | null {
  const fields = [
    ...document.querySelectorAll<HTMLElement>(
      "main [data-search-field] input, main textarea[data-search-field]",
    ),
  ];
  return (
    fields
      .filter((f) => f.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING)
      .at(-1) ?? null
  );
}

/** ArrowDown in a search field: the first row of the list under it (R54). */
export function rowAfter(field: HTMLElement): HTMLElement | null {
  const rows = [...document.querySelectorAll<HTMLElement>("main [data-roving]")].filter(
    (row) =>
      field.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING &&
      !("disabled" in row && row.disabled === true) &&
      !row.closest("[hidden], [inert]"),
  );
  return rows[0] ?? null;
}

/** ArrowDown with nothing focused focuses what `target` names, for a page whose first thing is not
 * a list (Calendar's day, or its Connect key) (R54). */
export function useFromRest(target: () => HTMLElement | null | undefined): void {
  const find = useRef(target);
  useEffect(() => {
    find.current = target;
  });
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.defaultPrevented || event.key !== "ArrowDown") return;
      if (event.metaKey || event.ctrlKey || event.altKey || !atRest() || overlaid()) return;
      const to = find.current();
      if (!to) return;
      event.preventDefault();
      to.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
}

/** The event `setRovingStop` sends a list, naming its new stop. */
const SET_STOP = "roving:set-stop";

/** Makes `row` its list's Tab stop without moving focus (a come-back in a window the keyboard did
 * not lead, keep-place): the next Tab or walking key on the list lands on it. Returns the list it
 * set, or null when `row` is in no list. */
export function setRovingStop(row: HTMLElement): HTMLElement | null {
  const list = row.closest<HTMLElement>("[data-roving-list]");
  if (!list) return null;
  list.dispatchEvent(new CustomEvent(SET_STOP, { detail: row }));
  return list;
}

export function useRovingList<E extends HTMLElement = HTMLElement>(options: RovingOptions = {}) {
  const list = useRef<E | null>(null);
  const active = useRef<HTMLElement | null>(null);
  const typed = useRef({ words: "", at: 0 });
  /** A stop of this list has had focus since it showed. */
  const entered = useRef(false);
  const opts = useRef(options);
  useEffect(() => {
    opts.current = options;
  });
  const walked = (el: HTMLElement) => (opts.current.inPageOrder ? rowsIn(el) : rovingRows(el));

  // Until the user has been in the list, its Tab stop is its first row: a row that was the first
  // one able to take focus while the rest were still disabled (What Atlas did's rows before their
  // links are read) must not keep the stop once they can.
  const sync = () => {
    if (list.current)
      active.current = oneTabStop(list.current, entered.current ? active.current : null);
  };

  const go = (row: HTMLElement | undefined, aheads: readonly HTMLElement[] = []) => {
    if (!row) return;
    active.current = row;
    sync();
    // The least move, at once, never under a pinned label and 12 px clear of the foot, and never
    // more than the row's height plus 24 px (R121, D-b4); focus itself never scrolls (it would
    // centre the row: W14). `aheads`: the next rows the same way, for a move across a section.
    row.focus({ preventScroll: true });
    arrowIntoView(row, aheads);
  };

  // The list's element, whenever it shows; rows come and go (a read lands, a section opens), and
  // one Tab stop stays as they do.
  const ref = (el: E | null) => {
    list.current = el;
    if (!el) return;
    el.dataset.rovingList = "";
    sync();
    // `setRovingStop`: the stop is set as if the row had been entered, and focus stays where it is.
    const setStop = (event: Event) => {
      const row: unknown = event instanceof CustomEvent ? (event.detail as unknown) : null;
      if (!(row instanceof HTMLElement) || !el.contains(row)) return;
      entered.current = true;
      active.current = row;
      sync();
    };
    el.addEventListener(SET_STOP, setStop);
    const watch = new MutationObserver(sync);
    watch.observe(el, {
      childList: true,
      subtree: true,
      attributeFilter: ["disabled", "hidden"],
    });
    // From rest the arrows enter the list, so the keyboard always has a place to start.
    const fromRest = (event: globalThis.KeyboardEvent) => {
      if (!opts.current.fromRest || event.defaultPrevented) return;
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      if (event.metaKey || event.ctrlKey || event.altKey || !atRest() || overlaid()) return;
      const rows = walked(el);
      const been = active.current && rows.includes(active.current) ? active.current : null;
      if (event.key === "ArrowUp" && !(been && entered.current)) return;
      // The lit card first when it is one of the stops, else the stop last focused, else the
      // first.
      const lit = rows.find((row) => row.closest(LIT_CARD));
      const to = (entered.current ? been : null) ?? lit ?? been ?? chosen(rows) ?? rows[0];
      if (!to) return;
      event.preventDefault();
      entered.current = true;
      go(to);
    };
    window.addEventListener("keydown", fromRest);
    return () => {
      window.removeEventListener("keydown", fromRest);
      el.removeEventListener(SET_STOP, setStop);
      watch.disconnect();
      list.current = null;
    };
  };

  const onFocus = (event: FocusEvent<E>) => {
    const row = event.target instanceof Element ? event.target.closest("[data-roving]") : null;
    if (row instanceof HTMLElement && list.current?.contains(row)) entered.current = true;
    if (!(row instanceof HTMLElement) || !list.current?.contains(row) || row === active.current)
      return;
    active.current = row;
    sync();
  };

  const onKeyDown = (event: KeyboardEvent<E>) => {
    const target = event.target;
    if (!(target instanceof HTMLElement) || !list.current) return;
    // A walking key on an element that holds rows (the list itself, or a gallery's own list inside
    // it, where focus rests after a pointer press or a come-back) is that element's own and lands
    // inside it: Home on its first row, End on its last, an arrow on the list's stop when the stop
    // is one of them, else on the first of them. Its default is prevented, so the page is never
    // thrown (A-KEYS-9 ruling 2, A-KEYS-10 ruling 1, A-KEYS-23 ruling 1).
    if (holdsRows(list.current, target) && WALKS.has(event.key)) {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      const rows = walked(target);
      const stop = active.current && rows.includes(active.current) ? active.current : rows[0];
      const to = event.key === "Home" ? rows[0] : event.key === "End" ? rows.at(-1) : stop;
      if (!to) return;
      event.preventDefault();
      entered.current = true;
      go(to);
      return;
    }
    // Only on a row itself: a field or a key inside a row keeps its own keys.
    if (!target.matches("[data-roving]")) return;
    if (event.nativeEvent.isComposing || event.defaultPrevented) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    // S1: a held Return or Space opens a row once. Its repeats press nothing, so a held key never
    // shuts what it opened, nor reaches what the opening put focus on.
    if ((event.key === "Enter" || event.key === " ") && event.repeat) {
      event.preventDefault();
      return;
    }
    // A long list inside this one (`components/long-list.tsx`) draws only what is in view: End from
    // a row before it is the long list's End, which scrolls to its last row and focuses it there
    // (Documents' Today rows above its long list; merge B1).
    const long = event.key === "End" ? list.current.querySelector("[data-long-list]") : null;
    if (long && !long.contains(target)) {
      const first = long instanceof HTMLElement ? rovingRows(long)[0] : undefined;
      if (first) {
        event.preventDefault();
        first.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
        return;
      }
    }
    const rows = walked(list.current);
    const at = rows.indexOf(target);
    if (at < 0) return;
    const move = (row: HTMLElement | undefined) => {
      event.preventDefault();
      // The next two rows the same way, so a move across a section stays within its cap (D-b4).
      const way = event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
      const at = row ? rows.indexOf(row) : -1;
      const aheads = way && at >= 0 ? [rows[at + way], rows[at + 2 * way]] : [];
      go(
        row,
        aheads.filter((next): next is HTMLElement => !!next),
      );
    };
    if (opts.current.columns) {
      if (event.key === "ArrowLeft") return move(rows[Math.max(at - 1, 0)]);
      if (event.key === "ArrowRight") return move(rows[Math.min(at + 1, rows.length - 1)]);
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        const step = lineStep(rows, target, event.key === "ArrowDown" ? 1 : -1);
        // ArrowUp on the first line goes to the page's field above it (Rule C.8).
        const field = !step && event.key === "ArrowUp" ? searchAbove(list.current) : null;
        if (field) {
          event.preventDefault();
          field.focus();
          return;
        }
        return move(step ?? target);
      }
    }
    // ArrowUp on the first row goes back to the page's search field above it (R54).
    if (event.key === "ArrowUp" && at === 0) {
      const field = searchAbove(list.current);
      if (field) {
        event.preventDefault();
        field.focus();
        return;
      }
    }
    if (STEPS.has(event.key)) return move(stepTo(event.key, rows, at));
    if (event.key === "Enter") {
      const open = opts.current.onOpen;
      if (open) {
        event.preventDefault();
        open(target);
      }
      return;
    }
    if (!opts.current.typeSelect || event.key.length !== 1 || event.key === " ") return;
    const now = Date.now();
    const words =
      (now - typed.current.at < TYPE_SELECT_MS ? typed.current.words : "") +
      event.key.toLowerCase();
    typed.current = { words, at: now };
    const hit = typeSelected(rows, at, words);
    if (hit) move(hit);
  };

  /** Focus the first row (Find's Return with several matches). */
  const focusFirst = () => {
    if (list.current) go(walked(list.current)[0]);
  };

  return { ref, onKeyDown, onFocus, focusFirst };
}
