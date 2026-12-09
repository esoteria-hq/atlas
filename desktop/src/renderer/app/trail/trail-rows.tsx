// The pieces of Activity's list: days, day cards, the integrated fold footer and a record's row.
import { useId, useRef } from "react";
import { useRepZone } from "../../api/settings";
import type { TrailEntry } from "../../api/trail";
import { figure } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon, type IconName } from "../../components/icon";
import { ListItem, listKey } from "../../components/long-list";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import { clockIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { CategoryTag, pillWorth } from "../approvals";
import { ROW_TIME } from "../../components/fold-row";
import { TrailRun, resultId } from "./TrailRun";
import {
  behindSaid,
  byAtlasItself,
  byWords,
  dayOf,
  iconOf,
  isQuiet,
  isWritten,
} from "./trail-words";

export interface Day {
  day: string;
  acted: TrailEntry[];
  wrote: TrailEntry[];
  quiet: TrailEntry[];
}

export type Weight = "acted" | "wrote" | "quiet";

export const DAY_CARD =
  "overflow-hidden rounded-sheet bg-paper-2 shadow-[inset_0_0_0_1px_var(--color-hair)]";

export const CARD_ROWS =
  "m-0 flex list-none flex-col p-0 [&>li+li]:border-t [&>li+li]:border-hair-2";

export const FLAT_ROWS = CARD_ROWS;

export function daysOf(records: readonly TrailEntry[], now: Date, zone: string | undefined): Day[] {
  const days: Day[] = [];
  for (const record of records) {
    const day = dayOf(record.display?.live ? now.toISOString() : record.at, now, zone);
    let last = days.at(-1);
    if (last?.day !== day) {
      last = { day, acted: [], wrote: [], quiet: [] };
      days.push(last);
    }
    if (isQuiet(record)) last.quiet.push(record);
    else if (isWritten(record)) last.wrote.push(record);
    else last.acted.push(record);
  }
  return days;
}

export function DayHead({ day }: { day: string }) {
  return <SectionLabel>{day}</SectionLabel>;
}

export function BehindLine({
  records,
  shown,
  controls,
  onToggle,
}: {
  records: readonly TrailEntry[];
  shown: boolean;
  controls?: string;
  onToggle: () => void;
}) {
  const described = useId();
  const description = behindSaid(records);
  return (
    <li className="list-none">
      <button
        data-raw="row"
        type="button"
        {...ROVING_ROW}
        aria-expanded={shown}
        aria-controls={controls}
        aria-describedby={description ? described : undefined}
        title={description || undefined}
        onClick={onToggle}
        className="flex w-full items-center justify-between gap-2 bg-paper/55 px-4 py-2.5 text-left text-meta font-medium text-ink-3 transition-colors duration-150 hover:bg-paper hover:text-ink"
      >
        <span>{`Behind the scenes · ${records.length}`}</span>
        <Icon name={shown ? "chevu" : "down"} size="xs" className="flex-none text-ink-3" />
      </button>
      {description && (
        <span id={described} hidden>
          {description}
        </span>
      )}
    </li>
  );
}

export function WroteHead() {
  const navigator = useNavigator();
  return (
    <SectionLabel as="h3">
      <button
        data-raw="word"
        type="button"
        onClick={() => navigator.go("documents")}
        className="inline-flex items-center gap-1.5 text-inherit transition-colors hover:text-ink"
      >
        Written for you
        <Icon name="right" size="xs" />
      </button>
    </SectionLabel>
  );
}

export function Row({
  record,
  weight,
  offline,
  runOpen,
  selected,
  narrow,
  showKindBadge = false,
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
  showKindBadge?: boolean;
  canOpen: boolean;
  onOpen: () => void;
  onCloseRun: () => void;
}) {
  const live = record.display?.live;
  const detail = record.display?.detail;
  const byValue = record.attribution?.by;
  const held = live === "writing" && offline;
  const working = live === "writing" && !held;
  const by = byWords(byValue);
  const said = [by, detail].filter(Boolean).join(" · ");
  const drawn = weight === "wrote" ? (detail?.match(/from “[^”]+”/)?.[0] ?? "") : said;
  const sub = held ? "Held until Atlas is back online" : drawn;
  const described = useId();
  const unsaid = !held && said !== drawn ? said : "";
  const state = record.flags?.unseen ? (weight === "wrote" ? ", unread" : ", new") : "";
  const money = moneyWords(record);
  const run = record.attribution?.inboxRun !== undefined;
  const button = useRef<HTMLButtonElement>(null);
  const zone = useRepZone();
  const when = live ? "now" : record.at ? clockIn(new Date(record.at), zone) : "";
  const describedBy = [unsaid || sub, money, when].filter(Boolean).join(", ");
  const quiet = weight === "quiet";
  const badge = showKindBadge && !quiet ? (weight === "acted" ? "Action" : "Written") : null;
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
          "group grid w-full min-w-0 grid-cols-[30px_minmax(0,1fr)_auto] items-center gap-3 text-left transition-colors duration-150 enabled:hover:bg-paper/65",
          "[:root[data-keyboard]_&:focus-visible]:relative [:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper [:root[data-keyboard]_&:focus-visible]:[box-shadow:inset_0_0_0_1.5px_var(--color-ink)]",
          quiet ? "min-h-10 px-4 py-2" : "min-h-[54px] px-4 py-2.5",
          narrow && "min-[901px]:grid-cols-[30px_minmax(0,1fr)]",
          !quiet && "max-[640px]:grid-cols-[30px_minmax(0,1fr)] max-[640px]:items-start",
          (runOpen || selected) && "bg-paper shadow-[inset_3px_0_0_var(--color-ink)]",
        )}
      >
        <Mark icon={iconOf(record)} quiet={quiet} />
        <span className="flex min-w-0 flex-col gap-0.5">
          <b
            className={cn(
              quiet ? "text-meta leading-5" : "text-body leading-5",
              record.flags?.unseen ? "font-medium text-ink" : "font-normal text-ink-2",
              narrow && "min-[901px]:truncate",
              record.kind === "made" &&
                !live &&
                "decoration-hair underline-offset-4 group-hover:underline group-focus-visible:underline",
            )}
          >
            {record.text}
          </b>
          {(sub || badge) && (
            <span
              className={cn(
                "flex min-w-0 flex-wrap items-center gap-1.5 text-faint leading-4 text-ink-3",
                byAtlasItself(byValue) && "text-ink-2",
                working && "working",
              )}
            >
              {badge && (
                <span className="rounded-[6px] bg-paper px-1.5 py-0.5 text-faint font-medium text-ink-2">
                  {badge}
                </span>
              )}
              {sub && (
                <span className={cn("min-w-0", narrow && "min-[901px]:truncate")}>{sub}</span>
              )}
            </span>
          )}
        </span>
        <span
          className={cn(
            "flex flex-col items-end gap-0.5 text-right tabular-nums",
            !quiet &&
              "max-[640px]:col-start-2 max-[640px]:-mt-1 max-[640px]:flex-row max-[640px]:items-baseline max-[640px]:gap-2",
            narrow && "min-[901px]:hidden",
          )}
        >
          {record.value?.financial ? (
            <CategoryTag figureOnly financial={record.value.financial} />
          ) : (
            <Worth worth={record.value?.worth} />
          )}
          <span
            className={cn(
              "text-faint whitespace-nowrap text-ink-3",
              weight === "wrote" && !live && ROW_TIME,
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
  if (tagged?.amount) return `${tagged.word} ${tagged.amount}`;
  const worth = record.value?.worth;
  if (!worth || worth === "answer" || (!worth.other && worth.usd === 0)) return "";
  return `${worth.book === "grow" ? "Grow" : "Save"} ${figure(worth)}`;
}

function Worth({ worth }: { worth: NonNullable<TrailEntry["value"]>["worth"] }) {
  if (!worth || worth === "answer") return null;
  if (!worth.other && worth.usd === 0) return null;
  return (
    <span className="inline-flex items-center gap-1.5 text-body font-medium whitespace-nowrap text-ink">
      <BookMark book={worth.book} />
      {figure(worth)}
    </span>
  );
}

function Mark({ icon, quiet }: { icon: IconName; quiet: boolean }) {
  return (
    <span
      className={cn(
        "grid place-items-center",
        quiet
          ? "size-6 justify-self-center text-ink-3"
          : "size-[30px] rounded-[10px] bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
      )}
    >
      <Icon name={icon} size="s" />
    </span>
  );
}

export const rowId = (record: TrailEntry) => `record-${record.id.replace(/[^\w-]/g, "-")}`;
