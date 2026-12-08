// What Atlas did as one long list, drawn only where the user looks.
import { Children, type ComponentProps, type ReactNode, useState } from "react";
import type { TrailRecord } from "../../api/trail";
import { LongList } from "../../components/long-list";
import type { EarlierStop } from "../../components/use-earlier-focus";
import { cn } from "../../lib/utils";
import { behindKey, BehindLine, type Day, DayHead, type Weight, WroteHead } from "./trail-rows";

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

interface Unplaced {
  line: Weight | null;
  place: (slice: Slice) => SheetPart;
}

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
            key: behindKey(day),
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
  list,
  keepStop,
  keepPager,
  earlier,
  children,
}: {
  days: readonly Day[];
  row: (record: TrailRecord, weight: Weight) => ReactNode;
  forceOpen: (quiet: readonly TrailRecord[]) => boolean;
  inView: string | null;
  list: Pick<ComponentProps<"div">, "ref" | "onKeyDown" | "onFocus">;
  keepStop: EarlierStop | null;
  keepPager: boolean;
  earlier: {
    known: ReadonlySet<string>;
    available: boolean;
    openable: (record: TrailRecord) => boolean;
  } | null;
  children?: ReactNode;
}) {
  const [unfolded, setUnfolded] = useState<ReadonlySet<string>>(
    () =>
      new Set(
        days
          .filter((day) =>
            keepStop?.kind === "row"
              ? day.quiet.some((record) => record.id === keepStop.key)
              : keepStop?.shown && behindKey(day) === keepStop.key,
          )
          .map((day) => day.day),
      ),
  );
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
              focusKey={part.key}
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
  const parts = partsOf(days, shownOf, Children.toArray(children).length > 0);
  const openable = earlier
    ? parts.filter((part) => part.kind === "row" && earlier.openable(part.record))
    : [];
  const target = earlier
    ? (openable.find((part) => !earlier.known.has(part.key)) ??
      (earlier.available ? undefined : openable.at(-1)))
    : undefined;
  const keep = target ? [target.key] : keepPager || earlier?.available ? ["end"] : [];
  if (keepStop !== null) keep.push(keepStop.key);
  return (
    <div {...list} className="min-w-0" data-earlier-target={target?.key}>
      <LongList
        items={parts}
        keyOf={(part) => part.key}
        typeOf={(part) => (part.kind === "row" ? part.weight : part.kind)}
        isRow={(part) => part.kind === "row"}
        estimate={60}
        draw={draw}
        inView={inView}
        keep={keep}
        initialFocusKey={keepStop?.kind === "fold" ? keepStop.key : keepPager ? "end" : undefined}
      />
    </div>
  );
}
