// What Atlas did as one long list (`components/long-list.tsx`), drawn only where the user looks:
// each day's heading, and each of its rows, "Written for you" label and "Behind the scenes" fold
// row, flat on the page with the short list's gaps and hairlines (TrailList.tsx, REDESIGN-R5 P2;
// the FE pass's look, ported at merge B1 from main's sheet).
import { Children, type ReactNode, useState } from "react";
import type { TrailRecord } from "../../api/trail";
import { LongList } from "../../components/long-list";
import { cn } from "../../lib/utils";
import { BehindLine, type Day, DayHead, type Weight, WroteHead } from "./trail-rows";

/** A part's place in its day: whether it starts or ends the day, and whether a hairline parts it
 * from the row above (between rows of one weight, as the short list's FLAT_ROWS). */
interface Slice {
  top: boolean;
  bottom: boolean;
  rule: boolean;
}

type Part =
  | { kind: "day"; key: string; day: string; first: boolean }
  | SheetPart
  | { kind: "end"; key: string };

type SheetPart =
  | { kind: "row"; key: string; record: TrailRecord; weight: Weight; last: boolean; slice: Slice }
  | { kind: "wrote"; key: string; count: number; slice: Slice }
  | {
      kind: "behind";
      key: string;
      day: string;
      records: TrailRecord[];
      shown: boolean;
      slice: Slice;
    };

/** A part of a day before its place is known; `line` is the weight of a record's row (a hairline
 * parts a row from a row of its own weight above it, as FLAT_ROWS does), null for a label. */
interface Unplaced {
  line: Weight | null;
  place: (slice: Slice) => SheetPart;
}

/** A day's sheet: what Atlas did, then what it wrote under its heading, then its housekeeping's
 * line and, unfolded, its rows. */
function sheetOf(day: Day, shown: boolean): SheetPart[] {
  const lines = (records: readonly TrailRecord[], weight: Weight) =>
    records.map((record, i): Unplaced => ({
      line: weight,
      place: (slice) => ({
        kind: "row",
        key: record.id,
        record,
        weight,
        last: i === records.length - 1,
        slice,
      }),
    }));
  const wrote: Unplaced[] = day.wrote.length
    ? [
        {
          line: null,
          place: (slice) => ({
            kind: "wrote",
            key: `${day.day}:wrote`,
            count: day.wrote.length,
            slice,
          }),
        },
        ...lines(day.wrote, "wrote"),
      ]
    : [];
  const quiet: Unplaced[] = day.quiet.length
    ? [
        {
          line: null,
          place: (slice) => ({
            kind: "behind",
            key: `${day.day}:behind`,
            day: day.day,
            records: day.quiet,
            shown,
            slice,
          }),
        },
        ...(shown ? lines(day.quiet, "quiet") : []),
      ]
    : [];
  const sheet = [...lines(day.acted, "acted"), ...wrote, ...quiet];
  return sheet.map(({ line, place }, i) =>
    place({
      top: i === 0,
      bottom: i === sheet.length - 1,
      rule: line !== null && sheet[i - 1]?.line === line,
    }),
  );
}

function partsOf(days: readonly Day[], shownOf: (day: Day) => boolean, ends: boolean): Part[] {
  const parts = days.flatMap((day, d): Part[] => [
    { kind: "day", key: `${day.day}:day`, day: day.day, first: d === 0 },
    ...sheetOf(day, shownOf(day)),
  ]);
  return ends ? [...parts, { kind: "end", key: "end" }] : parts;
}

export function TrailLong({
  days,
  row,
  forceOpen,
  inView,
  children,
}: {
  days: readonly Day[];
  row: (record: TrailRecord, weight: Weight) => ReactNode;
  /** Whether a day's housekeeping shows whatever its fold says. */
  forceOpen: (quiet: readonly TrailRecord[]) => boolean;
  inView: string | null;
  /** What the list ends with: Show earlier. */
  children?: ReactNode;
}) {
  // The days whose housekeeping the user unfolded, kept here as their lines come and go.
  const [unfolded, setUnfolded] = useState<ReadonlySet<string>>(new Set());
  const shownOf = (day: Day) => unfolded.has(day.day) || forceOpen(day.quiet);
  const fold = (day: string, shown: boolean) => {
    const next = new Set(unfolded);
    if (shown) next.delete(day);
    else next.add(day);
    setUnfolded(next);
  };
  const draw = (part: Part) => {
    if (part.kind === "day")
      return (
        // The short list's gaps: between days, and under a day's heading.
        <div className={cn(!part.first && "pt-8")}>
          <DayHead day={part.day} />
        </div>
      );
    if (part.kind === "end")
      return (
        <ol role="presentation" className="m-0 list-none p-0 pt-8">
          {children}
        </ol>
      );
    const { top, rule } = part.slice;
    return (
      // As the short list: 12 px from a label to its first row, 32 px above Written for you and
      // Behind the scenes, and a hairline from the text column between rows (FLAT_ROWS).
      <div
        className={cn(
          "relative",
          part.kind !== "row" && !top && "pt-8",
          part.kind === "row" && top && "pt-3",
          part.kind === "wrote" && "pb-3",
          part.kind === "row" &&
            rule &&
            "pt-px before:pointer-events-none before:absolute before:top-0 before:right-4 before:left-14 before:border-t before:border-hair-2",
        )}
      >
        {part.kind === "wrote" ? (
          <WroteHead />
        ) : part.kind === "behind" ? (
          <ul role="presentation" className="m-0 list-none p-0">
            <BehindLine
              records={part.records}
              shown={part.shown}
              onToggle={() => fold(part.day, part.shown)}
            />
          </ul>
        ) : (
          <ul
            role="presentation"
            className={cn(
              "m-0 list-none p-0",
              part.weight === "quiet" && "pl-6",
              part.weight === "quiet" && part.last && "pb-1.5",
            )}
          >
            {row(part.record, part.weight)}
          </ul>
        )}
      </div>
    );
  };
  return (
    <LongList
      items={partsOf(days, shownOf, Children.toArray(children).length > 0)}
      keyOf={(part) => part.key}
      typeOf={(part) => (part.kind === "row" ? part.weight : part.kind)}
      isRow={(part) => part.kind === "row"}
      estimate={60}
      draw={draw}
      inView={inView}
    />
  );
}
