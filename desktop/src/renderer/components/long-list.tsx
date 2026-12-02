// A long list draws only the parts in view and a few spare, as T3 Code's lists do (Legend List,
// `@legendapp/list`, sharing the page's own scrollbar): Needs you, What Atlas did and Documents
// can hold hundreds of rows where five to ten fit on screen. A list at or under `LONG_LIST` rows
// draws every row as it always has; above it, the page hands its rows over as parts (a heading, a
// row, a footer), each drawing its own share of the sheet it sits on (`SheetSlice`). Home and End
// on a row reach the list's true ends, drawing them first; an item named by `inView` (a notice's
// card, a record asked for elsewhere) is scrolled to and drawn. A part named in `keep` (Needs
// you's open card) stays drawn however far the list scrolls, so what the user left in it stays.
// To a screen reader the list is one list of its rows, each saying where it stands among them all
// (`ListItem`), since most aren't drawn. A long chat draws its messages on the same terms
// (`app/session/LongChat.tsx`), sharing how a list finds what it scrolls (`useScroller`).
import { LegendList, type LegendListRef } from "@legendapp/list/react";
import {
  type ComponentProps,
  createContext,
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
  use,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { attempt } from "../lib/attempt";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { nextFrame } from "../lib/timers";
import { cn } from "../lib/utils";
import { rovingRows } from "./use-roving-list";

/** What Legend List holds in place: the part the user reads, through data changes and parts
 * growing above it. */
const HOLD_IN_PLACE = { data: true, size: true } as const;

/** Above this many rows a list draws only what is in view; at or under it, every row. */
export const LONG_LIST = 60;

/** Whether a list of `count` rows draws only what is in view. */
export const isLong = (count: number) => count > LONG_LIST;

/** How far past the screen, above and below, parts stay drawn (px): a few rows' spare. */
export const SPARE_PX = 400;

/** The element that scrolls the page the list is on: the window's page (`main`), else the nearest
 * ancestor that scrolls. */
export function scrollerOf(element: HTMLElement): HTMLElement | null {
  for (let at = element.parentElement; at; at = at.parentElement) {
    if (at.tagName === "MAIN") return at;
    const { overflowY } = getComputedStyle(at);
    if (overflowY === "auto" || overflowY === "scroll") return at;
  }
  return null;
}

/** The element a long list scrolls (`scrollerOf`), found once the list's box (`attach`) is drawn
 * and again as the window resizes: a narrow window may scroll the page instead of a pane. */
export function useScroller<Box extends HTMLElement>() {
  const [scroller, setScroller] = useState<HTMLElement | null>(null);
  const box = useRef<Box | null>(null);
  useEffect(() => {
    const pick = () => setScroller(box.current ? scrollerOf(box.current) : null);
    window.addEventListener("resize", pick);
    return () => window.removeEventListener("resize", pick);
  }, []);
  const attach = (element: Box | null) => {
    box.current = element;
    setScroller(element ? scrollerOf(element) : null);
  };
  return { scroller, box, attach };
}

/** Each row's place among `rows`, by its key, counted from 1. */
export const placesOf = <T,>(rows: readonly T[], keyOf: (row: T) => string) =>
  new Map(rows.map((row, at) => [keyOf(row), at + 1]));

/** Where a row of a long list stands: its place among the list's rows, and how many there are. */
const Place = createContext<{ at: number; of: number } | null>(null);

export function Placed({
  at,
  of,
  children,
}: {
  at: number | undefined;
  of: number;
  children: ReactNode;
}) {
  return <Place value={at === undefined ? null : { at, of }}>{children}</Place>;
}

/** A list's row (`li`). In a long list it says where it stands among all the list's rows, drawn
 * or not (WAI-ARIA's `aria-posinset` and `aria-setsize`), and is a list item whatever it is drawn
 * in: each part draws its own `ul role="presentation"`, whose `li` would otherwise be none. */
export function ListItem(props: ComponentProps<"li">) {
  const place = use(Place);
  if (!place) return <li {...props} />;
  return <li {...props} role="listitem" aria-posinset={place.at} aria-setsize={place.of} />;
}

/** Where a part of a long list stands among its rows, for a part that is no list item: a long
 * chat's message (`article`), which a log may hold where it may hold no list item. Nothing in a
 * short list, or outside one. */
export function usePlace(): { "aria-posinset"?: number; "aria-setsize"?: number } {
  const place = use(Place);
  return place ? { "aria-posinset": place.at, "aria-setsize": place.of } : {};
}

/** A row's key, on the row of a list drawn whole, so the place the user reads at is known by it
 * when the list grows long (`KeepsPlace`). */
export const listKey = (key: string) => ({ "data-list-key": key }) as const;

/** Where the user reads in a list drawn whole: the row at the top of what they see, by its key,
 * and how far below the top of the view it starts (above it when negative). */
interface ReadingPlace {
  key: string;
  top: number;
}

const StartAt = createContext<RefObject<ReadingPlace | null> | null>(null);

/** The row at the top of what the user sees of a list drawn whole, and where it starts. */
function readingPlace(box: HTMLElement): ReadingPlace | null {
  const rows = [...box.querySelectorAll<HTMLElement>("[data-list-key]")];
  const scroller = rows[0] ? scrollerOf(rows[0]) : null;
  if (!scroller) return null;
  const edge = scroller.getBoundingClientRect().top;
  const reading = rows.find((row) => row.getBoundingClientRect().bottom > edge);
  const key = reading?.dataset.listKey;
  return reading && key ? { key, top: reading.getBoundingClientRect().top - edge } : null;
}

/** Holds a list that grows long under the user (What Atlas did's Show earlier, a card arriving):
 * while it is drawn whole, where they read (`readingPlace`) is noted as it draws and scrolls, and
 * the long list it becomes opens there, so the page never jumps. Adds no box of its own. */
export function KeepsPlace({ long, children }: { long: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement | null>(null);
  const place = useRef<ReadingPlace | null>(null);
  useLayoutEffect(() => {
    if (!long && box.current) place.current = readingPlace(box.current);
  });
  useEffect(() => {
    const element = box.current;
    if (!element || long) return;
    const onScroll = (event: Event) => {
      if (event.target instanceof Node && event.target.contains(element))
        place.current = readingPlace(element);
    };
    document.addEventListener("scroll", onScroll, { capture: true, passive: true });
    return () => document.removeEventListener("scroll", onScroll, { capture: true });
  }, [long]);
  return (
    <div ref={box} className="contents">
      <StartAt value={place}>{children}</StartAt>
    </div>
  );
}

export function LongList<T>({
  items,
  keyOf,
  draw,
  typeOf,
  isRow,
  estimate,
  sticky,
  groupGap = 0,
  inView = null,
  keep = [],
  className,
}: {
  items: readonly T[];
  keyOf: (item: T) => string;
  /** One part, as the page draws it; drawn again whenever this function changes. */
  draw: (item: T) => ReactNode;
  /** Whether a part is one of the list's rows, which a screen reader counts (`ListItem`). */
  isRow: (item: T) => boolean;
  /** A part's kind (a heading, a row): parts of a kind are taken to be as tall as those of it
   * already drawn, so the scrollbar is near right before every part is. */
  typeOf: (item: T) => string;
  /** A part's height before any is measured (px). */
  estimate: number;
  /** A heading part that stays at the top while its group scrolls under it. */
  sticky?: (item: T) => boolean;
  /** The space (px) between a group's end and the next heading, where a pinned heading leaves. */
  groupGap?: number;
  /** A part to scroll to and draw, whenever it changes and once it is in the list. */
  inView?: string | null;
  /** Parts kept drawn however far the list scrolls, so their own state (a field opened, a key
   * pressed) stays as the user left it. */
  keep?: readonly string[];
  className?: string;
}) {
  const { scroller, box, attach } = useScroller<HTMLDivElement>();
  const list = useRef<LegendListRef | null>(null);
  // Grown long under the user: open where they read it drawn whole (`KeepsPlace`).
  const startAt = use(StartAt);
  const [start] = useState(() => {
    const at = startAt?.current;
    const index = at ? items.findIndex((item) => keyOf(item) === at.key) : -1;
    return at && index !== -1 ? { index, viewOffset: at.top } : null;
  });
  // The part holding focus stays drawn, however far the list scrolls, until focus leaves it.
  const [focused, setFocused] = useState<string | null>(null);
  const found = inView !== null && items.some((item) => keyOf(item) === inView);
  useEffect(() => {
    if (!scroller || !found || inView === null) return;
    void list.current?.scrollToKey({
      key: inView,
      viewPosition: 0.5,
      animated: !prefersReducedMotion(),
    });
  }, [scroller, found, inView]);
  const stuck = sticky ? items.flatMap((item, index) => (sticky(item) ? [index] : [])) : undefined;
  usePushedHeads(scroller, box, list, stuck, groupGap);
  const rows = items.filter(isRow);
  const places = placesOf(rows, keyOf);

  // Home and End go to the list's ends, which may not be drawn yet: scroll there, then focus the
  // row at that end once it is.
  const toEnd = async (event: KeyboardEvent<HTMLDivElement>) => {
    const end = event.key === "End";
    if (!end && event.key !== "Home") return;
    if (event.metaKey || event.ctrlKey || event.altKey || event.nativeEvent.isComposing) return;
    if (!(event.target instanceof HTMLElement) || !event.target.matches("[data-roving]")) return;
    event.preventDefault();
    event.stopPropagation();
    await attempt(
      list.current?.scrollToIndex({
        index: end ? items.length - 1 : 0,
        viewPosition: end ? 1 : 0,
        animated: false,
      }) ?? Promise.resolve(),
    );
    nextFrame(() => {
      const rows = box.current ? rovingRows(box.current) : [];
      const row = end ? rows.at(-1) : rows[0];
      row?.focus();
      row?.scrollIntoView({ block: "nearest" });
    });
  };

  return (
    <div
      ref={attach}
      role="list"
      data-long-list=""
      onKeyDown={(event) => void toEnd(event)}
      onFocus={(event) => {
        const part = event.target.closest<HTMLElement>("[data-long-part]")?.dataset.longPart;
        if (part !== undefined && part !== focused) setFocused(part);
      }}
      onBlur={(event) => {
        const to = event.relatedTarget;
        if (!(to instanceof Node && event.currentTarget.contains(to))) setFocused(null);
      }}
      className={cn("long-list", className)}
    >
      <LegendList
        ref={list}
        data={items}
        scrollElement={scroller}
        recycleItems={false}
        keyExtractor={keyOf}
        getItemType={typeOf}
        estimatedItemSize={estimate}
        drawDistance={SPARE_PX}
        stickyHeaderIndices={stuck}
        initialScrollIndex={start ?? undefined}
        // Parts put in or grown above what the user reads (earlier records slotting into a day
        // above it, a card opening) leave it where it is on screen, as the page's own scroll
        // anchoring does for a list drawn whole.
        maintainVisibleContentPosition={HOLD_IN_PLACE}
        alwaysRender={{ keys: focused === null ? [...keep] : [...keep, focused] }}
        extraData={[draw, places]}
        renderItem={({ item }) => (
          <div data-long-part={keyOf(item)} className="contents">
            <Placed at={places.get(keyOf(item))} of={rows.length}>
              {draw(item)}
            </Placed>
          </div>
        )}
      />
    </div>
  );
}

/** A pinned heading is pushed up as its group ends, as a section's own sticky heading is by its
 * section's end, instead of the next heading drawn over it: how far, as `--pushed` on the list
 * (main-window.css moves the pinned heading by it). Set on the element as the page scrolls, never
 * through a render. */
function usePushedHeads(
  scroller: HTMLElement | null,
  box: RefObject<HTMLDivElement | null>,
  list: RefObject<LegendListRef | null>,
  stuck: readonly number[] | undefined,
  gap: number,
) {
  useEffect(() => {
    if (!scroller || !stuck?.length) return;
    const push = () => {
      const state = list.current?.getState();
      const element = box.current;
      if (!state || !element) return;
      const at = scroller.getBoundingClientRect().top - element.getBoundingClientRect().top;
      const pinned = stuck.filter((index) => state.positionAtIndex(index) <= at).length - 1;
      const head = stuck[pinned];
      const next = stuck[pinned + 1];
      const by =
        head === undefined || next === undefined
          ? 0
          : Math.min(0, state.positionAtIndex(next) - gap - at - state.sizeAtIndex(head));
      element.style.setProperty("--pushed", `${by}px`);
    };
    push();
    scroller.addEventListener("scroll", push, { passive: true });
    return () => scroller.removeEventListener("scroll", push);
  }, [scroller, box, list, stuck, gap]);
}

/** One part's share of a sheet of rows (a rounded card with a hairline ring): its top corners
 * when it starts the sheet, its bottom ones when it ends it, the ring's sides between, and the
 * hairline above it when a row is above it on the same sheet. `ring` is the sheet's own: `outer`
 * around it, its rows clipped to its corners (Needs you's lines); `inner` inside it, on paper (What
 * Atlas did's days). */
export function SheetSlice({
  top,
  bottom,
  rule,
  ring,
  children,
}: {
  top: boolean;
  bottom: boolean;
  rule: boolean;
  ring: "outer" | "inner";
  children: ReactNode;
}) {
  const round = cn(top && "rounded-t-sheet", bottom && "rounded-b-sheet");
  const outer = ring === "outer";
  return (
    <div className={cn("relative isolate", !outer && cn("bg-paper-2", round))}>
      <div className={cn(rule && "border-t border-hair-2", outer && cn("overflow-hidden", round))}>
        {children}
      </div>
      {/* The sheet's ring cut to this part: drawn whole on a box running past the part's open
          ends and clipped there, under its rows as a sheet's own ring is. */}
      <span
        aria-hidden="true"
        className={cn(
          "pointer-events-none absolute -z-10 overflow-hidden",
          outer
            ? cn("-inset-x-px", top ? "-top-px" : "top-0", bottom ? "-bottom-px" : "bottom-0")
            : "inset-0",
        )}
      >
        <span
          className={cn(
            "absolute inset-x-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
            outer ? "rounded-[calc(var(--radius-sheet)+1px)]" : "rounded-sheet",
            top ? "top-0" : "-top-4",
            bottom ? "bottom-0" : "-bottom-4",
          )}
        />
      </span>
    </div>
  );
}
