// What Activity's rows are made of: a record's days and words, and its line in another page's list.
import { useId, useRef } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailEntry } from "../../api/trail";
import { figure } from "../../api/worth";
import { Money } from "../../components/book-mark";
import { Icon, type IconName } from "../../components/icon";
import { ListItem, listKey } from "../../components/long-list";
import { ROVING_ROW } from "../../components/use-roving-list";
import { clockIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { CategoryTag, pillWorth } from "../approvals";
import { ROW_TIME } from "../../components/fold-row";
import { bookWord } from "../../lib/words";
import { RecordMark } from "./RecordMark";
import { TrailRun, resultId } from "./TrailRun";
import { byAtlasItself, byIcon, byWords, dayOf, isQuiet, isWritten } from "./trail-words";

export interface Day {
  day: string;
  /** When it was; null for what has no date. */
  at: number | null;
  /** What Atlas did and wrote in it, the latest first. */
  things: TrailEntry[];
  /** Its housekeeping, folded at the day's end. */
  quiet: TrailEntry[];
}

export type Weight = "acted" | "wrote" | "quiet";

export const weightOf = (record: TrailEntry): Weight =>
  isQuiet(record) ? "quiet" : isWritten(record) ? "wrote" : "acted";

/** Rows on the page itself, ruled from their words, their hover standing a little outside them. */
export const FLAT_ROWS =
  "-mx-3 my-0 flex list-none flex-col p-0 [&>li+li]:before:mx-3 [&>li+li]:before:block [&>li+li]:before:h-px [&>li+li]:before:bg-hair-2 [&>li+li]:before:content-['']";

export function daysOf(records: readonly TrailEntry[], now: Date, zone: string | undefined): Day[] {
  const days: Day[] = [];
  for (const record of records) {
    const day = dayOf(record.display?.live ? now.toISOString() : record.at, now, zone);
    let last = days.at(-1);
    if (last?.day !== day) {
      last = {
        day,
        at: record.display?.live ? now.getTime() : record.at ? Date.parse(record.at) : null,
        things: [],
        quiet: [],
      };
      days.push(last);
    }
    (isQuiet(record) ? last.quiet : last.things).push(record);
  }
  return days;
}

interface RowWords {
  /** Whose say-so it went on, or the chat a file came from: what is drawn. */
  readonly sub: string;
  /** All of it, for a screen reader. */
  readonly described: string;
  /** What its name ends in while it is new. */
  readonly state: string;
  readonly when: string;
  readonly working: boolean;
  readonly mark: IconName | null;
}

/** What a record's row says beside its own words. */
export function useRowWords(record: TrailEntry, weight: Weight, offline: boolean): RowWords {
  const zone = useRepZone();
  const live = record.display?.live;
  const detail = record.display?.detail;
  const byValue = record.attribution?.by;
  const held = live === "writing" && offline;
  const wrote = weight === "wrote";
  const said = [byWords(byValue), detail].filter(Boolean).join(" · ");
  // The rest is read out and in its tooltip.
  const drawn = wrote ? (detail?.match(/from “[^”]+”/)?.[0] ?? "") : said;
  const sub = held ? "Held until Atlas is back online" : drawn;
  const unsaid = !held && said !== drawn ? said : "";
  const when = live ? "now" : record.at ? clockIn(new Date(record.at), zone) : "";
  return {
    sub,
    described: [unsaid || sub, moneyWords(record), when].filter(Boolean).join(", "),
    state: record.flags?.unseen ? (wrote ? ", unread" : ", new") : "",
    when,
    working: live === "writing" && !held,
    mark: held ? "clock" : wrote ? null : byIcon(byValue),
  };
}

export function Row({
  record,
  weight,
  offline,
  runOpen,
  selected,
  narrow,
  canOpen,
  onOpen,
  onCloseRun,
}: {
  record: TrailEntry;
  weight: Weight;
  offline: boolean;
  runOpen: boolean;
  selected: boolean;
  narrow: boolean;
  canOpen: boolean;
  onOpen: () => void;
  onCloseRun: () => void;
}) {
  const {
    sub,
    described: describedBy,
    state,
    when,
    working,
    mark,
  } = useRowWords(record, weight, offline);
  const described = useId();
  const run = record.attribution?.inboxRun !== undefined;
  const button = useRef<HTMLButtonElement>(null);
  const quiet = weight === "quiet";
  const wrote = weight === "wrote";
  return (
    <ListItem className="flex flex-col" {...listKey(record.id)}>
      <button
        data-raw="row"
        ref={button}
        id={rowId(record)}
        type="button"
        {...ROVING_ROW}
        disabled={!canOpen && !run}
        aria-current={runOpen || selected ? "true" : undefined}
        aria-expanded={run ? runOpen : undefined}
        aria-controls={run ? resultId(record) : undefined}
        aria-label={`${record.text}${state}`}
        aria-describedby={describedBy ? described : undefined}
        onClick={onOpen}
        className={cn(
          "group flex w-full min-w-0 items-center gap-3 rounded-[10px] px-3 text-left transition-colors duration-150 enabled:hover:bg-paper data-lit:bg-paper",
          "[:root[data-keyboard]_&:focus-visible]:relative [:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper [:root[data-keyboard]_&:focus-visible]:[box-shadow:inset_0_0_0_1.5px_var(--color-ink)]",
          quiet ? "min-h-10 py-1" : "min-h-12 py-2",
          (runOpen || selected) && "bg-paper shadow-[inset_0_0_0_1px_var(--color-hair)]",
        )}
      >
        <RecordMark record={record} className={quiet ? "text-ink-3" : "text-ink-2"} />
        <b
          className={cn(
            "min-w-0 flex-1",
            quiet ? "text-meta leading-5" : "text-body leading-5",
            record.flags?.unseen ? "font-medium text-ink" : "font-normal text-ink-2",
            wrote ? "truncate" : narrow ? "min-[901px]:truncate" : "",
          )}
          title={wrote ? record.text : undefined}
        >
          {record.text}
        </b>
        {sub && (
          <span
            title={sub}
            className={cn(
              "flex max-w-[34%] flex-none items-center gap-1.5 text-faint text-ink-3 max-[640px]:hidden",
              wrote && "max-w-[40%]",
              byAtlasItself(record.attribution?.by) && "text-ink-2",
              working && "working",
              narrow && "min-[901px]:hidden",
            )}
          >
            {mark && <Icon name={mark} size="xs" className="flex-none" />}
            <span className="min-w-0 truncate">{sub}</span>
          </span>
        )}
        <span
          className={cn(
            "flex flex-none items-center justify-end gap-3 text-right",
            narrow && "min-[901px]:hidden",
          )}
        >
          <RowWorth record={record} />
          <span
            className={cn(
              "min-w-14 text-faint whitespace-nowrap text-ink-3",
              wrote && !record.display?.live && ROW_TIME,
              wrote && "min-w-0",
            )}
          >
            {when}
          </span>
        </span>
      </button>
      {describedBy && (
        <span id={described} hidden>
          {describedBy}
        </span>
      )}
      {runOpen && (
        <TrailRun
          record={record}
          onClose={() => {
            onCloseRun();
            button.current?.focus();
          }}
        />
      )}
    </ListItem>
  );
}

function moneyWords(record: TrailEntry): string {
  const tagged = record.value?.financial ? pillWorth({ financial: record.value.financial }) : null;
  if (tagged?.amount) return `${tagged.amount} ${tagged.word}`;
  const worth = record.value?.worth;
  if (!worth || worth === "answer" || (!worth.other && worth.usd === 0)) return "";
  return `${figure(worth)} ${bookWord(worth.book)}`;
}

/** What it was worth, researched or as the engine tallies it; nothing for an answer or none. */
export function RowWorth({ record }: { record: TrailEntry }) {
  if (record.value?.financial) return <CategoryTag figureOnly financial={record.value.financial} />;
  const worth = record.value?.worth;
  if (!worth || worth === "answer" || (!worth.other && worth.usd === 0)) return null;
  return <Money book={worth.book} figure={figure(worth)} />;
}

export const rowId = (record: TrailEntry) => `record-${record.id.replace(/[^\w-]/g, "-")}`;
