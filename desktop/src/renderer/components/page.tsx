// The page frame every page but Home and a session keeps, and the pieces pages share (ported from
// old
// Atlas apps/desktop/src/renderer/paper/page.tsx).
import {
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  use,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { cn } from "../lib/utils";
import { useSomethingLit } from "../store/lit-card";
import { useKeysWait } from "../store/reach";
import type { SaidAs } from "../store/say";
import { Icon, type IconName } from "./icon";
import { WithoutLight } from "./lit-card";
import { Orb } from "./orb/Orb";
import { ComposeKeycaps, SayingBars, useSaid } from "./say";
import { Button } from "./ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { after, nextFrame } from "../lib/timers";
import { useComposeKey } from "../lib/compose-key";

/** One stat: its icon, its figure or word, and the word after it; `content` when the word is the
 * user's data, not Atlas's own. */
export type Stat = readonly [icon: IconName, value: ReactNode, word?: string, content?: boolean];

/**
 * One of the Atlas line's moves; the `primary` one with words for its label is also a say phrase.
 */
export interface LineAct extends SaidAs {
  label: ReactNode;
  run: () => void;
  /** The line's one ink key; the rest are quiet. */
  primary?: boolean;
}

/** The reading column: 760 px of content, centred in the pane, the title included. */
export const READ_COLUMN = "mx-auto w-full max-w-[856px] px-12 max-[760px]:px-4";

export function Page({
  title,
  head,
  ownTitle = false,
  stats = [],
  right,
  line,
  docked = false,
  measure = "wide",
  className,
  children,
}: {
  title?: ReactNode;
  icon?: IconName;
  /** A page that is one person draws its own head in place of the icon and title. */
  head?: ReactNode;
  /** The page draws its title itself, so the frame draws no head. */
  ownTitle?: boolean;
  stats?: readonly Stat[];
  /** The page's own keys at the head's right end (the Calendar's month arrows). */
  right?: ReactNode;
  /** The Atlas line, or the page's ask box standing in its place. */
  line?: ReactNode;
  /** The page ends in a foot box pinned to the bottom of the window. */
  docked?: boolean;
  /** `read`: one centred 760 px column. `wide`: the grid pages' frame. */
  measure?: "read" | "wide";
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div
      data-page-column={measure}
      className={cn(
        "flex flex-col gap-8 pt-4 max-[760px]:gap-6 max-[760px]:pt-3",
        measure === "read" ? READ_COLUMN : "mx-auto w-full max-w-[1120px] px-12 max-[760px]:px-4",
        docked ? "min-h-full" : "pb-24",
        className,
      )}
    >
      {ownTitle
        ? null
        : (head ?? (
            <div className="flex flex-wrap items-end gap-x-5 gap-y-3">
              <div className="flex min-w-0 flex-col gap-1">
                <h1
                  tabIndex={-1}
                  className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
                >
                  {title}
                </h1>
                {stats.length > 0 && <Stats stats={stats} />}
              </div>
              {right && (
                <div className="ml-auto flex flex-wrap items-center gap-2 max-[760px]:ml-0 max-[760px]:w-full">
                  {right}
                </div>
              )}
            </div>
          ))}
      {line}
      {children}
    </div>
  );
}

function Stats({ stats }: { stats: readonly Stat[] }) {
  return (
    <ul
      aria-label="At a glance"
      className="m-0 flex list-none flex-wrap items-center gap-x-2 gap-y-0.5 p-0 text-meta text-ink-3"
    >
      {stats.slice(0, 3).map(([icon, value, word, content], i) => (
        <li key={`${i}-${icon}-${word ?? ""}`} className="inline-flex items-center gap-2">
          {i > 0 && (
            <span aria-hidden="true" className="text-ink-4">
              ·
            </span>
          )}
          <span>
            <b className="font-medium text-ink tabular-nums">{value}</b>
            {word && <> {content ? <span data-content="">{word}</span> : word}</>}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Pressing the line asks about the page: `cue` says so at rest after the Compose key; `seen` is
 * the words printed after "and" when the cue's own words don't start with Ask. */
export interface LineKey {
  cue: string;
  seen?: string;
  run: () => void;
}

/** One sentence the page offers to ask, at the line's right end; said or clicked, it starts a new
 * chat with those words. */
export interface LineExample {
  words: string;
  run: () => void;
  /** What saying it does, when that is more than its click (its pick reported as said). */
  spoken?: () => void;
}

/** What Atlas noticed here, in one sentence beside its orb, with at most two moves. With `ask`,
 * the orb and the sentence are a key to the page's ask. With `example`, the line's right end
 * offers that sentence in the cue's place. On a Work page (`WithoutLight`) the line has no orb. */
export function AtlasLine({
  text,
  acts = [],
  ask,
  askKey,
  example,
}: {
  text: ReactNode;
  acts?: readonly LineAct[];
  ask?: LineKey;
  /** The key itself, for focus to come back to. */
  askKey?: Ref<HTMLButtonElement>;
  example?: LineExample;
}) {
  useSaid(
    example
      ? [
          {
            words: example.words,
            run: example.run,
            spoken: example.spoken,
            effect: "goes",
            doing: "Asking Atlas",
          },
        ]
      : [],
  );
  const said = (
    <div className="min-w-0 grow basis-auto text-body text-ink [&_span]:text-ink-3">{text}</div>
  );
  const cue = example && <LineExampleCue example={example} />;
  const plain = use(WithoutLight);
  if (!ask) {
    return (
      <div className="@container flex min-h-12 items-start gap-3">
        {/* The orb stays beside the sentence's first line, its centre on that line's centre. */}
        {!plain && (
          <span className="flex-none self-start pt-3">
            <Orb size={24} />
          </span>
        )}
        <div className={WORDS_BOX}>
          {said}
          {cue}
        </div>
        <LineActs acts={acts} className={ACTS_ON_ROW} />
      </div>
    );
  }
  return (
    <div className="@container flex min-h-12 items-start gap-3">
      <div className={cn(WORDS_BOX, "pl-9")}>
        <button
          ref={askKey}
          type="button"
          onClick={ask.run}
          className="group relative -my-[13px] -ml-9 flex min-w-0 grow basis-auto rounded-[10px] py-[13px] pl-9 text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
        >
          <span className="absolute top-3 left-0">
            <Orb size={24} />
          </span>
          {said} <span className="sr-only">{ask.cue}</span>
        </button>
        {cue}
      </div>
      <LineActs acts={acts} className={ACTS_ON_ROW} />
    </div>
  );
}

const WORDS_BOX = "flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 py-[13px]";
const ACTS_ON_ROW = "flex-none self-start pt-[9px]";

function LineExampleCue({ example }: { example: LineExample }) {
  const key = useComposeKey();
  const quiet = useSomethingLit();
  if (!key) return null;
  return (
    <span
      data-ask-cue=""
      aria-hidden={quiet || undefined}
      inert={quiet || undefined}
      className={cn(
        "inline-flex flex-none items-center gap-1.5 text-faint text-ink-3 @max-[479px]:hidden",
        quiet && "invisible",
      )}
    >
      <span>{key.how}</span>
      <ComposeKeycaps />
      <span>and ask</span>
      <button
        data-raw="word"
        type="button"
        onClick={example.run}
        className="inline-flex min-h-6 items-center rounded-[6px] px-0.5 font-medium whitespace-nowrap text-ink-2 transition-[color,transform] duration-[120ms] ease-paper hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ink active:scale-[0.98]"
      >
        “{example.words}”
      </button>
    </span>
  );
}

/**
 * The Atlas line's moves, two at most; a said change waits out its Undo here, in the moves' place.
 */
export function LineActs({ acts, className }: { acts: readonly LineAct[]; className?: string }) {
  const shown = acts.slice(0, 2);
  const key = useComposeKey();
  const waiting = useSaid(
    shown.flatMap(({ label, ...act }) =>
      act.primary && typeof label === "string" ? [{ ...act, words: label }] : [],
    ),
  );
  if (waiting.length > 0) {
    return (
      <SayingBars waiting={waiting} className={cn("min-w-0 max-[760px]:basis-full", className)} />
    );
  }
  if (shown.length === 0) return null;
  const said = shown.some((act) => act.primary && typeof act.label === "string");
  return (
    <div className={cn("flex items-center gap-1.5 max-[760px]:basis-full", className)}>
      {said && key && (
        <span className="mr-0.5 flex flex-none items-center gap-1 text-faint text-ink-3">
          <span>{key.how}</span>
          <ComposeKeycaps />
          <span>and say</span>
        </span>
      )}
      {[...shown]
        .sort((a, b) => Number(!!b.primary) - Number(!!a.primary))
        .map((act, i) =>
          act.primary && typeof act.label === "string" ? (
            <button
              key={i}
              type="button"
              data-line-act=""
              onClick={act.run}
              className="cursor-pointer border-0 bg-transparent p-0 text-faint font-medium text-ink underline-offset-2 hover:underline focus-visible:underline"
            >
              <span aria-hidden="true">“</span>
              {act.label}
              <span aria-hidden="true">”</span>
            </button>
          ) : (
            <Button key={i} variant="ghost" size="sm" onClick={act.run}>
              {act.label}
            </Button>
          ),
        )}
    </div>
  );
}

/**
 * The one section label, its count after it; `after`: quiet words between the label and the count.
 */
export function SectionLabel({
  id,
  as: Tag = "h2",
  count,
  after,
  said,
  tone,
  className,
  children,
}: {
  /** Words read after the label and never drawn. */
  said?: string;
  id?: string;
  as?: "h2" | "h3" | "div";
  count?: number;
  after?: ReactNode;
  /** "stopped": the `after` words, or with none the label's own, say Atlas is stopped. */
  tone?: "stopped";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Tag
      data-section-label=""
      className={cn("m-0 flex items-baseline gap-2 text-faint font-medium text-ink-3", className)}
    >
      {tone === "stopped" && !after ? (
        <span className="inline-flex items-baseline gap-1 font-medium text-ink">
          <Icon name="pause" size="xs" className="size-[10px] self-center text-ink" />
          <span id={id}>{children}</span>
        </span>
      ) : (
        <span id={id}>
          {children}
          {said && <span className="sr-only"> {said}</span>}
        </span>
      )}
      {after && (
        <span
          className={cn(
            tone === "stopped"
              ? "inline-flex items-baseline gap-1 font-medium text-ink"
              : "font-normal",
          )}
        >
          {tone === "stopped" && (
            <Icon name="pause" size="xs" className="size-[10px] self-center text-ink" />
          )}
          <span>{after}</span>
        </span>
      )}
      {count !== undefined && (
        <span data-label-count="" className="-ml-0.5 inline-flex items-baseline gap-1.5">
          <span aria-hidden="true" className="font-normal text-ink-3">
            ·
          </span>
          <span className="tabular-nums">{count}</span>
        </span>
      )}
    </Tag>
  );
}

export function Section({
  label,
  right,
  anchor,
  className,
  children,
}: {
  label: ReactNode;
  right?: ReactNode;
  /** Its row in the app map (`atlas/ui_map.json`), which a link in Atlas's answer opens at. */
  anchor?: string;
  className?: string;
  children?: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      data-ui-anchor={anchor}
      className={cn("flex flex-col gap-3", className)}
    >
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <SectionLabel id={id}>{label}</SectionLabel>
        {right}
      </div>
      {children}
    </section>
  );
}

export function Card({ label, children }: { label: ReactNode; children?: ReactNode }) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-3 rounded-paper-2 bg-paper-2 px-5 py-sheet shadow-(--shadow-sheet)"
    >
      <h2 id={id} className="label m-0">
        {label}
      </h2>
      {children}
    </section>
  );
}

export interface TabSpec<K extends string> {
  key: K;
  label: string;
  count?: number;
  icon?: IconName;
  /** A mark after its word that something there needs the user, named for a screen reader. */
  flag?: string;
  /** Its row in the app map (`atlas/ui_map.json`), which a link in Atlas's answer opens at. */
  anchor?: string;
}

const SEGMENTS = 4;

/** A tab row is one Tab stop; the arrows, Home and End move inside it. Past four tabs, the rest
 * sit in one menu key at its end, drawn as a segment; picked from it, the key names that tab. */
export function Tabs<K extends string>({
  tabs,
  current,
  onPick,
  label,
  moreLabel = "More",
  fold = true,
  look = "segments",
  snug = false,
}: {
  tabs: readonly TabSpec<K>[];
  current: K;
  onPick: (key: K) => void;
  label: string;
  /** The menu key's accessible name, when the tabs run past four. */
  moreLabel?: string;
  /** Past four tabs, fold the rest into one menu key; false draws every tab. */
  fold?: boolean;
  /** Segments on one grey track, or keys apart with the picked one in ink. */
  look?: "segments" | "keys";
  /** Segments 8 px each side of their word with no gap between them, so more fit one line (an
   * area's kinds in its 300 px right column). */
  snug?: boolean;
}) {
  const row = useRef<HTMLDivElement>(null);
  const keys = look === "keys";
  const folds = fold && tabs.length > SEGMENTS;
  const shown = folds ? tabs.slice(0, SEGMENTS - 1) : tabs;
  const rest = folds ? tabs.slice(SEGMENTS - 1) : [];
  const inRest = rest.find((tab) => tab.key === current);
  const nonePicked = !tabs.some((tab) => tab.key === current);
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const edge = event.key === "Home" ? 0 : event.key === "End" ? shown.length - 1 : null;
    if (!step && edge === null) return;
    event.preventDefault();
    const at = shown.findIndex((tab) => tab.key === current);
    const next = edge ?? (Math.max(at, 0) + step + shown.length) % shown.length;
    const tab = shown[next];
    if (tab) onPick(tab.key);
    nextFrame(() => {
      const picked = row.current?.querySelectorAll('[role="tab"]')[next];
      if (picked instanceof HTMLElement) picked.focus();
    });
  };
  return (
    <div
      className={cn(
        "flex flex-wrap self-start",
        keys ? "gap-1.5" : "gap-0.5 rounded-full bg-paper-3 p-[3px]",
      )}
    >
      <div
        ref={row}
        role="tablist"
        aria-label={label}
        onKeyDown={onKey}
        className={cn("flex flex-wrap", keys ? "gap-1.5" : snug ? "gap-0" : "gap-0.5")}
      >
        {shown.map((tab, i) => {
          const on = tab.key === current;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={on}
              data-ui-anchor={tab.anchor}
              tabIndex={on || ((inRest || nonePicked) && i === 0) ? 0 : -1}
              onClick={() => onPick(tab.key)}
              className={
                keys
                  ? cn(KEY, keyLook(on))
                  : cn(SEGMENT, snug && "px-2", segmentLook(on, !!tab.flag))
              }
            >
              {tab.icon && <Icon name={tab.icon} size="s" />}
              {tab.label}
              {tab.flag && <span className="sr-only">, {tab.flag}</span>}
              {tab.count !== undefined && (
                <>
                  {" "}
                  <span
                    className={
                      keys
                        ? cn("tabular-nums", on ? "text-paper-2" : "text-ink-3")
                        : "text-[11px] text-ink-3"
                    }
                  >
                    {tab.count}
                  </span>
                </>
              )}
            </button>
          );
        })}
      </div>
      {rest.length > 0 && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              data-raw="segment"
              aria-label={inRest ? `${moreLabel}: ${inRest.label}` : moreLabel}
              className={cn(
                SEGMENT,
                segmentLook(
                  !!inRest,
                  rest.some((tab) => tab.flag),
                ),
              )}
            >
              <span>{inRest ? inRest.label : "More"}</span>
              {inRest?.count !== undefined && (
                <span className="text-[11px] text-ink-3">{inRest.count}</span>
              )}
              <Icon name="down" size="xs" className="-mr-1" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuRadioGroup
              value={inRest?.key ?? ""}
              onValueChange={(key) => {
                const tab = rest.find((t) => t.key === key);
                if (tab) onPick(tab.key);
              }}
            >
              {rest.map((tab) => (
                <DropdownMenuRadioItem key={tab.key} value={tab.key}>
                  <span>
                    {tab.label}
                    {tab.count !== undefined && (
                      <>
                        {" "}
                        <span className="text-[11px] text-ink-3">{tab.count}</span>
                      </>
                    )}
                  </span>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
}

const SEGMENT =
  "inline-flex h-[30px] items-center gap-[7px] rounded-full px-3.5 text-meta font-medium whitespace-nowrap transition-colors duration-150 max-[760px]:flex-[1_0_auto] max-[760px]:justify-center";

const KEY =
  "inline-flex h-[30px] items-center gap-1.5 rounded-full px-3 text-meta whitespace-nowrap transition-colors duration-150 ease-paper motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink";

const keyLook = (on: boolean) =>
  on ? "bg-ink font-medium text-paper-2" : "bg-paper text-ink-2 hover:bg-paper-3";

const segmentLook = (on: boolean, flagged: boolean) =>
  on
    ? "bg-paper-2 text-ink shadow-(--shadow-sheet)"
    : flagged
      ? "text-ink"
      : "text-ink-3 hover:text-ink";

/** An empty state: one line of what will appear here and, only if the user can cause it, one key
 * under it. `inline` keeps it in the flow of a panel. */
export function Empty({
  title,
  inline = false,
  children,
}: {
  icon?: IconName;
  title: ReactNode;
  inline?: boolean;
  /** The one key, when the user can cause what will appear here. */
  children?: ReactNode;
}) {
  return (
    <div
      data-empty=""
      className={cn("flex flex-col items-center gap-3 text-center", inline ? "py-6" : "mt-[18vh]")}
    >
      <h2 className="m-0 text-body font-normal text-ink-2">{title}</h2>
      {children}
    </div>
  );
}

/** A read that did not answer: one line saying what did not happen, then Try again. While Atlas is
 * out of reach Try again waits, and the read goes again on its own once Atlas is back. */
export function ReadFailed({
  what,
  onRetry,
  busy = false,
  refresh = false,
}: {
  /** What Atlas couldn't read: "its cards", "your people". */
  what: string;
  onRetry: () => void;
  busy?: boolean;
  /** An earlier read still shows: Atlas couldn't refresh it. */
  refresh?: boolean;
}) {
  useSaid([{ words: "Try again", run: onRetry, effect: "goes", doing: "Trying again" }]);
  const unreachable = useKeysWait();
  return (
    <p role="alert" data-read-failed="" className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="text-body font-medium text-ink">
        {refresh
          ? `Atlas couldn't refresh ${what}.`
          : `Atlas couldn't read ${what}. Nothing was changed.`}
      </span>
      <Button variant="ghost" size="sm" disabled={busy || unreachable} onClick={onRetry}>
        Try again
      </Button>
    </p>
  );
}

/** Loading rows at their final height, drawn only after `SKELETON_AFTER_MS`; callers draw it only
 * where nothing is showing yet. */
export function Skeleton({
  rows = 3,
  height = 44,
  lines: given,
  columns = 1,
}: {
  rows?: number;
  height?: 44 | 54 | 56;
  lines?: number;
  columns?: 1 | 3;
}) {
  const lines = given ?? (height >= 54 ? 2 : 1);
  const [shown, setShown] = useState(false);
  useEffect(() => after(SKELETON_AFTER_MS, () => setShown(true)), []);
  return (
    <div
      aria-busy="true"
      aria-label="Loading"
      data-skeleton=""
      className={columns === 3 ? "grid grid-cols-3 gap-3" : "flex flex-col"}
    >
      {shown &&
        Array.from({ length: rows }, (_, row) => (
          <div key={row} style={{ height }} className="flex flex-col justify-center gap-2 px-3">
            {Array.from({ length: lines }, (_, line) => (
              <i
                key={line}
                className={cn(
                  "block h-3 animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none",
                  line > 0 ? "w-[42%]" : row % 2 ? "w-[58%]" : "w-[72%]",
                )}
              />
            ))}
          </div>
        ))}
    </div>
  );
}

export const SKELETON_AFTER_MS = 300;
