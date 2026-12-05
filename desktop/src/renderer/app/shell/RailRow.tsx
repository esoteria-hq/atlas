// One rail row and its count (the page rows, Search, the Work row and its areas), the row sizes
// they share, and which place the rail lights. Rail.tsx draws the rows, RailWork.tsx the Work row
// and its areas, and RailMenus.tsx the account menu with them.
import type { ComponentProps, ReactNode } from "react";
import { useId } from "react";
import { cn } from "../../lib/utils";
import { RAIL_PARENT, type Section } from "./nav";
import { needYou } from "../connectors/connector-words";
import { StoppedMark } from "./RailIcon";

/** R211, restated by 10.21 G4: at 674 px of window height and under the folded rail's rows are
 * 28 px, 2 px apart, and its group gaps 6 px. 674 is measured, not picked: with the open rail's
 * row sizes (10.21 ruling 2) it is the greatest window height at which the folded middle overflows,
 * at 1280 wide with the traffic lights, so above it the folded rail fits with the open sizes and
 * nothing moves on the fold; under it the short rows give the middle back its room. */
// Important: a 560 px window matches the 760 px rule too, which would otherwise win.
export const SHORT_FOLDED_ROW = "[@media(max-height:674px)]:h-7!";
/** V-R17: an open rail row stands 33 px from the next at 760 px of window height and over (31 px
 * tall and the 2 px between), 29 px under (29 px tall, no gap): 1 px less each than before, which
 * pays for the lockup's clear space from the traffic lights. 10.21 ruling 2: folded rows take the
 * same sizes, so no row moves on the fold. */
export const RAIL_ROW = "h-[31px] [@media(max-height:760px)]:h-[29px]";

/** A count is drawn whole or not at all: never in the fading row (10.21 ruling 1). */
const NO_COUNT_IN_FADE = "[[data-fade-peek]_&]:invisible";

/** The rail's one lit place: the account row on Settings' Account tab, the place itself (or the
 * rail page a screen is reached from) elsewhere. */
export function railPlace(nav: { section: Section; tab?: string | null }): {
  lit: Section | null;
  onAccount: boolean;
} {
  const onAccount = nav.section === "settings" && nav.tab === "account";
  return { lit: onAccount ? null : (RAIL_PARENT[nav.section] ?? nav.section), onAccount };
}

/** How the count reads: on ink (something stopping Atlas) or on grey, and its words for a screen
 * reader. */
export interface Badge {
  tone: "ink" | "grey";
  /** What the button's name says of the count, where it says more than a number. */
  said?: string;
  /** The number drawn, where it is fewer than the count the name says (R70); none drawn at 0. */
  shown?: number;
}

/** A row's count after its words: on a rail row, and on Connectors in the account menu. */
export function RailCount({ tone, children }: { tone: Badge["tone"]; children: number }) {
  return (
    <span
      data-rail-badge={tone}
      className={cn(
        "grid h-[18px] min-w-[18px] place-items-center rounded-full px-1.5 text-[11px] leading-none font-medium tabular-nums",
        NO_COUNT_IN_FADE,
        tone === "grey" ? "bg-paper-3 text-ink" : "bg-ink text-paper-2",
      )}
    >
      {children}
    </span>
  );
}

/** A rail row. A row's own props (its key handling, its ref) pass through to the button. */
export function RailButton({
  label,
  here,
  folded,
  onAhead,
  needs,
  badge,
  stopped = false,
  end,
  children,
  ...trigger
}: {
  label: string;
  here: boolean;
  folded: boolean;
  /** The pointer came over it, or the keyboard to it: its page may be read before it opens. */
  onAhead?: () => void;
  /** How many there need the user: a count after its name, a dot on its icon when folded. */
  needs?: number;
  /** Its count's look and words, where the page says more than a number (Needs you). */
  badge?: Badge;
  /** A work area, or the Work row while the areas are hidden: Atlas is stopped on something
   * there (S3), the pause mark at its end. */
  stopped?: boolean;
  /** What sits at the row's end after its words (a key, a chevron), hidden when folded. */
  end?: ReactNode;
  children: ReactNode;
} & Omit<ComponentProps<"button">, "children">) {
  const drawn = badge?.shown ?? needs;
  const stoppedId = useId();
  return (
    <>
      <button
        data-raw="tab"
        data-fade-row=""
        type="button"
        {...trigger}
        // Needs you's own count says what it is; a work area's says what needs you there.
        aria-label={
          needs
            ? `${label}, ${label === "Needs you" ? (badge?.said ?? needs) : needYou(needs)}`
            : label
        }
        aria-current={here ? "page" : undefined}
        aria-describedby={stopped ? stoppedId : undefined}
        title={folded ? label : undefined}
        onPointerEnter={onAhead}
        onFocus={(event) => {
          trigger.onFocus?.(event);
          onAhead?.();
        }}
        className={cn(
          "flex w-full items-center gap-2.5 rounded-[10px] px-2.5 text-left text-body whitespace-nowrap text-ink-2 transition-colors duration-150",
          RAIL_ROW,
          "hover:bg-paper-3 hover:text-ink data-[state=open]:bg-paper-3 data-[state=open]:text-ink",
          here &&
            "rail-here bg-paper-2 font-medium text-ink shadow-(--shadow-sheet) hover:bg-paper-2",
          folded && cn("justify-center px-0", SHORT_FOLDED_ROW),
          // The key that holds the keyboard's place is painted after its neighbours and after the
          // head, so its ring lies whole over a lit page's pill above or below it and over the
          // head's foot (10.17 ruling 1). One line for Search, the page rows and the Work row.
          "[:root[data-keyboard]_&:focus-visible]:z-1",
        )}
      >
        <span className="relative inline-flex">
          {children}
          {/* Folded, the count sits on the icon as a small number, never a dot, beside the glyph
            so the glyph stays whole: it overlaps the glyph's box by 2 px (R81). */}
          {folded && drawn ? (
            <span
              data-rail-badge-folded=""
              className={cn(
                "absolute -top-[7px] left-[calc(100%-2px)] grid h-[16px] min-w-[16px] place-items-center rounded-full px-1 text-[11px] leading-none font-medium ring-2 ring-paper tabular-nums",
                // A count is never drawn over: it stays above a neighbour's raised ring, as it
                // sits on its own (10.17 ruling 2).
                "z-2",
                NO_COUNT_IN_FADE,
                badge?.tone === "grey" ? "bg-paper-3 text-ink" : "bg-ink text-paper-2",
              )}
            >
              {drawn}
            </span>
          ) : null}
        </span>
        {!folded && <span className="min-w-0 flex-1 truncate">{label}</span>}
        {!folded && stopped && <StoppedMark />}
        {!folded && end}
        {!folded && drawn ? <RailCount tone={badge?.tone ?? "ink"}>{drawn}</RailCount> : null}
      </button>
      {stopped && (
        <span id={stoppedId} hidden>
          Atlas is stopped on something here
        </span>
      )}
    </>
  );
}
