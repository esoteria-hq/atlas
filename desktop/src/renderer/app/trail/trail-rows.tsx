// The pieces of What Atlas did's list: days, a day's heading, the fold row and a record's row.
import { useId, useRef } from "react";
import type { TrailRecord } from "../../api/trail";
import { figure } from "../../api/worth";
import { BookMark } from "../../components/book-mark";
import { Icon, type IconName } from "../../components/icon";
import { ListItem, listKey } from "../../components/long-list";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import { useRepZone } from "../../api/settings";
import { clockIn, dayKeyIn } from "../../lib/time";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { behindSaid, byAtlasItself, byWords, dayOf, iconOf, isQuiet } from "./trail-words";
import { resultId, TrailRun } from "./TrailRun";
import { CategoryTag, pillWorth } from "../approvals";
import { FoldRow, ROW_TIME } from "../home";

export interface Day {
  id: string;
  day: string;
  acted: TrailRecord[];
  wrote: TrailRecord[];
  quiet: TrailRecord[];
}

export type Weight = "acted" | "wrote" | "quiet";

export const FLAT_ROWS = cn(
  "m-0 flex list-none flex-col p-0",
  "[&>li+li]:relative [&>li+li]:pt-px [&>li+li]:before:pointer-events-none [&>li+li]:before:absolute [&>li+li]:before:top-0 [&>li+li]:before:right-4 [&>li+li]:before:left-14 [&>li+li]:before:border-t [&>li+li]:before:border-hair-2",
);

export const behindKey = (day: Day) => `${day.id}:behind`;

export function daysOf(
  records: readonly TrailRecord[],
  now: Date,
  zone: string | undefined,
): Day[] {
  const days: Day[] = [];
  for (const record of records) {
    const at = record.live ? now.toISOString() : record.at;
    const day = dayOf(at, now, zone);
    let last = days.at(-1);
    if (last?.day !== day) {
      last = {
        id: at ? dayKeyIn(Date.parse(at), zone) : "undated",
        day,
        acted: [],
        wrote: [],
        quiet: [],
      };
      days.push(last);
    }
    if (isQuiet(record)) last.quiet.push(record);
    else if (record.kind === "made" && !record.out && !record.worth) last.wrote.push(record);
    else last.acted.push(record);
  }
  return days;
}

export function DayHead({ day }: { day: string }) {
  return <SectionLabel>{day}</SectionLabel>;
}

export function BehindLine({
  focusKey,
  records,
  shown,
  controls,
  onToggle,
}: {
  focusKey: string;
  records: readonly TrailRecord[];
  shown: boolean;
  controls?: string;
  onToggle: () => void;
}) {
  return (
    <FoldRow
      focusKey={focusKey}
      words={`Behind the scenes · ${records.length}`}
      expanded={shown}
      controls={controls}
      description={behindSaid(records)}
      indent={false}
      onOpen={onToggle}
    />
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
        className="inline-flex items-center gap-[10px] text-inherit transition-colors hover:text-ink"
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
  canOpen,
  onOpen,
  onCloseRun,
}: {
  record: TrailRecord;
  weight: Weight;
  offline: boolean;
  runOpen: boolean;
  selected: boolean;
  narrow: boolean;
  canOpen: boolean;
  onOpen: () => void;
  onCloseRun: () => void;
}) {
  const held = record.live === "writing" && offline;
  const working = record.live === "writing" && !held;
  const by = byWords(record.by);
  const said = [by, record.detail].filter(Boolean).join(" · ");
  const drawn = weight === "wrote" ? (record.detail?.match(/from “[^”]+”/)?.[0] ?? "") : said;
  const sub = held ? "Held until Atlas is back online" : drawn;
  const described = useId();
  const unsaid = !held && said !== drawn ? said : "";
  const state = record.unseen ? (weight === "wrote" ? ", unread" : ", new") : "";
  const money = moneyWords(record);
  const run = record.inboxRun !== undefined;
  const button = useRef<HTMLButtonElement>(null);
  const zone = useRepZone();
  const when = record.live ? "now" : record.at ? clockIn(new Date(record.at), zone) : "";
  const describedBy = [unsaid || sub, money, when].filter(Boolean).join(", ");
  const quiet = weight === "quiet";
  const line = weight !== "acted";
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
          "group grid w-full min-w-0 grid-cols-[28px_minmax(0,1fr)_auto] items-center gap-3 rounded-[10px] text-left transition-colors duration-150 enabled:hover:bg-paper/70",
          "[:root[data-keyboard]_&:focus-visible]:relative [:root[data-keyboard]_&:focus-visible]:z-[1] [:root[data-keyboard]_&:focus-visible]:bg-paper-2 [:root[data-keyboard]_&:focus-visible]:[box-shadow:var(--shadow-raise)]",
          weight === "acted"
            ? "min-h-[55px] px-4 py-2"
            : // A one-line row is 44 px, as every other one-line row is.
              weight === "wrote"
              ? "min-h-11 px-4 py-1.5"
              : "min-h-11 px-3 py-1.5",
          narrow && "min-[901px]:grid-cols-[28px_minmax(0,1fr)]",
          weight === "acted" &&
            "max-[640px]:grid-cols-[28px_minmax(0,1fr)] max-[640px]:items-start",
          (runOpen || selected) && "bg-paper shadow-[inset_0_0_0_1.5px_var(--color-ink)]",
        )}
      >
        <Mark icon={iconOf(record)} out={!!record.out} small={line} />
        <span
          className={cn(
            "flex min-w-0 gap-0.5",
            line ? "items-baseline gap-2 truncate" : "flex-col",
          )}
        >
          <b
            className={cn(
              // tailwind-merge drops a leading-* that a later text-* size follows.
              quiet ? "text-meta leading-5" : "text-[0.875rem] leading-5",
              record.unseen ? "font-medium text-ink" : "font-normal text-ink-2",
              line && "max-w-full flex-none truncate",
              narrow && "min-[901px]:truncate",
              record.kind === "made" &&
                !record.live &&
                "decoration-hair underline-offset-4 group-hover:underline group-focus-visible:underline",
            )}
          >
            {record.text}
          </b>
          {sub && (
            <span
              className={cn(
                "text-faint leading-4 text-ink-3",
                line && "min-w-0 truncate max-[640px]:hidden",
                byAtlasItself(record.by) && "text-ink",
                working && "working",
                narrow && "min-[901px]:truncate",
              )}
            >
              {sub}
            </span>
          )}
        </span>
        <span
          className={cn(
            "flex flex-col items-end gap-0.5 text-right tabular-nums",
            weight === "acted" &&
              "max-[640px]:col-start-2 max-[640px]:-mt-1.5 max-[640px]:flex-row max-[640px]:items-baseline max-[640px]:gap-2",
            narrow && "min-[901px]:hidden",
          )}
        >
          {record.financial ? (
            <CategoryTag figureOnly financial={record.financial} />
          ) : (
            <Worth worth={record.worth} />
          )}
          <span
            className={cn(
              "text-faint whitespace-nowrap text-ink-3",
              weight === "wrote" && !record.live && ROW_TIME,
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

function moneyWords(record: TrailRecord): string {
  const tagged = record.financial ? pillWorth({ financial: record.financial }) : null;
  if (tagged?.amount) return `${tagged.word} ${tagged.amount}`;
  const worth = record.worth;
  if (!worth || worth === "answer" || (!worth.other && worth.usd === 0)) return "";
  return `${worth.book === "grow" ? "Grow" : "Save"} ${figure(worth)}`;
}

function Worth({ worth }: { worth: TrailRecord["worth"] }) {
  if (!worth || worth === "answer") return null;
  if (!worth.other && worth.usd === 0) return null;
  return (
    <span className="inline-flex items-center gap-1.5 text-body font-medium whitespace-nowrap text-ink">
      <BookMark book={worth.book} />
      {figure(worth)}
    </span>
  );
}

function Mark({ icon, out, small }: { icon: IconName; out: boolean; small: boolean }) {
  return (
    <span
      className={cn(
        "grid place-items-center rounded-full",
        small ? "size-[24px] justify-self-center" : "size-[28px]",
        out
          ? "bg-ink text-paper-2"
          : small
            ? "text-ink-3"
            : "bg-paper text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]",
      )}
    >
      <Icon name={icon} size="s" />
    </span>
  );
}

export const rowId = (record: TrailRecord) => `record-${record.id.replace(/[^\w-]/g, "-")}`;
