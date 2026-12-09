// Activity as one long list, drawn only where the user looks.
import { Children, type ReactNode, useState } from "react";
import type { TrailRecord } from "../../api/trail";
import { LongList } from "../../components/long-list";
import { cn } from "../../lib/utils";
import { BehindLine, type Day, DayHead, type Weight, WroteHead } from "./trail-rows";

interface Slice {
  top: boolean;
  bottom: boolean;
  rule: boolean;
}

type Part =
  | { kind: "day"; key: string; day: string; hasWrote: boolean; first: boolean }
  | SheetPart
  | { kind: "end"; key: string };

type SheetPart =
  | { kind: "row"; key: string; record: TrailRecord; weight: Weight; last: boolean; slice: Slice }
  | {
      kind: "behind";
      key: string;
      day: string;
      records: TrailRecord[];
      shown: boolean;
      slice: Slice;
    };

interface Unplaced {
  place: (slice: Slice) => SheetPart;
}

function sheetOf(day: Day, shown: boolean): SheetPart[] {
  const lines = (records: readonly TrailRecord[], weight: Weight) =>
    records.map((record, i): Unplaced => ({
      place: (slice) => ({
        kind: "row",
        key: record.id,
        record,
        weight,
        last: i === records.length - 1,
        slice,
      }),
    }));
  const quiet: Unplaced[] = day.quiet.length
    ? [
        {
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
  const sheet = [...lines(day.acted, "acted"), ...lines(day.wrote, "wrote"), ...quiet];
  return sheet.map(({ place }, i) =>
    place({
      top: i === 0,
      bottom: i === sheet.length - 1,
      rule: i > 0,
    }),
  );
}

function partsOf(days: readonly Day[], shownOf: (day: Day) => boolean, ends: boolean): Part[] {
  const parts = days.flatMap((day, d): Part[] => [
    {
      kind: "day",
      key: `${day.day}:day`,
      day: day.day,
      hasWrote: day.wrote.length > 0,
      first: d === 0,
    },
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
  forceOpen: (quiet: readonly TrailRecord[]) => boolean;
  inView: string | null;
  children?: ReactNode;
}) {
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
        <div
          className={cn(
            "flex items-baseline justify-between gap-3 px-0.5 pb-2",
            !part.first && "pt-6",
          )}
        >
          <DayHead day={part.day} />
          {part.hasWrote && <WroteHead />}
        </div>
      );
    if (part.kind === "end")
      return (
        <ol role="presentation" className="m-0 list-none p-0 pt-6">
          {children}
        </ol>
      );
    const { top, bottom, rule } = part.slice;
    return (
      <div
        className={cn(
          "border-x border-hair bg-paper-2",
          top && "rounded-t-sheet border-t",
          bottom && "rounded-b-sheet border-b overflow-hidden",
          rule && "border-t border-t-hair-2",
        )}
      >
        {part.kind === "behind" ? (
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
            className={cn("m-0 list-none p-0", part.weight === "quiet" && "bg-paper/35")}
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
