// A long list draws only the parts in view and a few spare (Legend List), sharing the page's
// scrollbar.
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

const HOLD_IN_PLACE = { data: true, size: true } as const;

/** Above this many rows a list draws only what is in view; at or under it, every row. */
export const LONG_LIST = 60;

export const isLong = (count: number) => count > LONG_LIST;

export const SPARE_PX = 400;

/**
 * The element that scrolls the page the list is on: `main`, else the nearest ancestor that scrolls.
 */
export function scrollerOf(element: HTMLElement): HTMLElement | null {
  for (let at = element.parentElement; at; at = at.parentElement) {
    if (at.tagName === "MAIN") return at;
    const { overflowY } = getComputedStyle(at);
    if (overflowY === "auto" || overflowY === "scroll") return at;
  }
  return null;
}

/** The element a long list scrolls, found again as the window resizes: a narrow window may scroll
 * the page instead of a pane. */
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

/** A list's row (`li`); in a long list it carries its place among all the rows (`aria-posinset`,
 * `aria-setsize`), as each part draws its own `ul role="presentation"`. */
export function ListItem(props: ComponentProps<"li">) {
  const place = use(Place);
  if (!place) return <li {...props} />;
  return <li {...props} role="listitem" aria-posinset={place.at} aria-setsize={place.of} />;
}

/**
 * A long list part's place among its rows, for a part that is no list item; nothing in a short
 * list.
 */
export function usePlace(): { "aria-posinset"?: number; "aria-setsize"?: number } {
  const place = use(Place);
  return place ? { "aria-posinset": place.at, "aria-setsize": place.of } : {};
}

/**
 * A row's key on a list drawn whole, so the place the user reads at survives the list growing long.
 */
export const listKey = (key: string) => ({ "data-list-key": key }) as const;

interface ReadingPlace {
  key: string;
  top: number;
}

const StartAt = createContext<RefObject<ReadingPlace | null> | null>(null);

function readingPlace(box: HTMLElement): ReadingPlace | null {
  const rows = [...box.querySelectorAll<HTMLElement>("[data-list-key]")];
  const scroller = rows[0] ? scrollerOf(rows[0]) : null;
  if (!scroller) return null;
  const edge = scroller.getBoundingClientRect().top;
  const reading = rows.find((row) => row.getBoundingClientRect().bottom > edge);
  const key = reading?.dataset.listKey;
  return reading && key ? { key, top: reading.getBoundingClientRect().top - edge } : null;
}

/** Holds a list that grows long under the user: the long list it becomes opens where they read, so
 * the page never jumps. Adds no box of its own. */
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
  const startAt = use(StartAt);
  const [start] = useState(() => {
    const at = startAt?.current;
    const index = at ? items.findIndex((item) => keyOf(item) === at.key) : -1;
    return at && index !== -1 ? { index, viewOffset: at.top } : null;
  });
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
        // Parts put in or grown above what the user reads leave it in place, as scroll anchoring
        // does.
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

/** One part's share of a sheet of rows: its corners where it starts or ends the sheet, the ring's
 * sides between. `ring`: `outer` around the sheet, `inner` inside it, on paper. */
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
