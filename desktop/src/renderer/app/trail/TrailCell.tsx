// One record on Activity's lane: its mark in its own ink, its words, and under them its hour, whose
// say-so it went on and what it was worth.
import { type ReactNode, useId } from "react";
import type { TrailEntry } from "../../api/trail";
import { Icon } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { listKey } from "../../components/long-list";
import { ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { RecordMark } from "./RecordMark";
import { rowId, RowWorth, useRowWords, weightOf } from "./trail-rows";
import { behindSaid, iconOf } from "./trail-words";

export function TrailCell({
  record,
  offline,
  open,
  canOpen,
  onOpen,
  onReach,
}: {
  record: TrailEntry;
  offline: boolean;
  /** Its receipt stands beside it. */
  open: boolean;
  canOpen: boolean;
  onOpen: () => void;
  /** The arrows came to it. */
  onReach: () => void;
}) {
  const described = useId();
  const weight = weightOf(record);
  const { sub, described: said, state, when, working, mark } = useRowWords(record, weight, offline);
  // What the user asked for is what most of it is: only another's say-so is worth the line.
  const detail = record.display?.detail;
  const shown =
    record.attribution?.by?.kind !== "asked" ? sub : detail && detail !== "In chat" ? detail : "";
  // Its icon says it is an answer: what is shown is the question.
  const asked = /^Answered “(.+)”$/s.exec(record.text)?.[1];
  const words = asked ?? record.text;
  const light = lightOfIcon(iconOf(record));
  const run = record.attribution?.inboxRun !== undefined;
  return (
    <li className="min-w-0" {...listKey(record.id)}>
      <button
        data-raw="row"
        id={rowId(record)}
        type="button"
        {...ROVING_ROW}
        data-walk-item={light ?? ""}
        data-walk-name={when ? `${words} · ${when}` : words}
        data-light={light}
        disabled={!canOpen && !run}
        aria-current={open ? "true" : undefined}
        aria-expanded={run ? open : undefined}
        aria-label={`${record.text}${state}`}
        aria-describedby={said ? described : undefined}
        title={record.text}
        onClick={onOpen}
        onFocus={onReach}
        className="trail-cell"
      >
        <RecordMark record={record} solid className="trail-mark kind-ink" />
        <span className="flex min-w-0 flex-1 flex-col">
          <b
            className={cn(
              "line-clamp-2 text-body leading-5",
              record.flags?.unseen ? "font-medium text-ink" : "font-normal text-ink-2",
            )}
          >
            {words}
          </b>
          <span className="flex h-[18px] min-w-0 items-center gap-1.5 text-faint leading-[18px] text-ink-3">
            <span className="flex-none">{when}</span>
            {shown && (
              <span className={cn("flex min-w-0 items-center gap-1", working && "working")}>
                <span aria-hidden="true">·</span>
                {mark && <Icon name={mark} size="xs" className="flex-none" />}
                <span className="truncate">{shown}</span>
              </span>
            )}
            <span className="ml-auto flex-none pl-2 empty:hidden">
              <RowWorth record={record} />
            </span>
          </span>
        </span>
      </button>
      {said && (
        <span id={described} hidden>
          {said}
        </span>
      )}
    </li>
  );
}

/** A day's housekeeping, one place at its end until it is opened out. */
export function BehindCell({
  records,
  shown,
  onToggle,
}: {
  records: readonly TrailEntry[];
  shown: boolean;
  onToggle: () => void;
}) {
  const described = useId();
  const words = behindSaid(records);
  return (
    <li className="min-w-0">
      <button
        data-raw="row"
        type="button"
        {...ROVING_ROW}
        data-walk-item=""
        aria-expanded={shown}
        aria-describedby={words ? described : undefined}
        aria-label={`Behind the scenes · ${records.length}`}
        title={words || undefined}
        onClick={onToggle}
        className="trail-cell text-ink-3"
      >
        <Icon name="moon" className="trail-mark" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="text-body leading-5 text-ink-2">
            {`Behind the scenes · ${records.length}`}
          </span>
          <span className="truncate text-faint leading-[18px]">{words}</span>
        </span>
        <Icon name={shown ? "left" : "right"} size="xs" className="mt-1.5 flex-none" />
      </button>
      {words && (
        <span id={described} hidden>
          {words}
        </span>
      )}
    </li>
  );
}

/** The lane's own list of rows, a column at a time. */
export function TrailRows({ children }: { children: ReactNode }) {
  return <ul className="trail-rows">{children}</ul>;
}
