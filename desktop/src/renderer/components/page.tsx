// The page frame every page but Home and a session keeps, and the pieces pages share (ported from
// old
// Atlas apps/desktop/src/renderer/paper/page.tsx).
import {
  type KeyboardEvent,
  type ReactNode,
  type Ref,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { cn } from "../lib/utils";
import { useSomethingLit } from "../store/lit-card";
import { useKeysWait } from "../store/reach";
import type { SaidAs } from "../store/say";
import { AtlasOutPart } from "./atlas-out";
import { Icon, type IconName } from "./icon";
import { Lamp } from "./lamp";
import { Plate } from "./plate";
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
  about,
  right,
  line,
  measure = "wide",
  className,
  children,
}: {
  title?: ReactNode | undefined;
  /** A page that is one person draws its own head in place of the title. */
  head?: ReactNode | undefined;
  /** The page draws its title itself, so the frame draws no head. */
  ownTitle?: boolean | undefined;
  stats?: readonly Stat[] | undefined;
  /** What the page holds or how it stands, on the one line under the title every page shares. */
  about?: ReactNode | undefined;
  /** The page's own keys at the head's right end (the Calendar's month arrows). */
  right?: ReactNode | undefined;
  /** The Atlas line, or the page's ask box standing in its place. */
  line?: ReactNode | undefined;
  /** `read`: one centred 760 px reading column. `wide`: the 1024 px workspace frame. `walk`: the
   * window's height, its things going sideways (`Walk`), the page itself still. */
  measure?: "read" | "wide" | "walk" | undefined;
  className?: string | undefined;
  children?: ReactNode | undefined;
}) {
  return (
    <div
      data-page-column={measure}
      className={cn(
        "page-in flex flex-col pt-4 max-[760px]:pt-3",
        measure === "walk" ? "walk-page gap-6" : "gap-8 max-[760px]:gap-6",
        measure === "read" && READ_COLUMN,
        measure === "wide" && "mx-auto w-full max-w-[1120px] px-12 max-[760px]:px-4",
        measure === "walk" ? "pb-7" : "pb-24",
        className,
      )}
    >
      {ownTitle
        ? null
        : (head ?? (
            <div className="flex flex-wrap items-start gap-x-5 gap-y-3">
              <div className="flex min-w-0 flex-[1_1_260px] flex-col gap-1 self-start">
                <h1
                  tabIndex={-1}
                  className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
                >
                  {title}
                </h1>
                {(stats.length > 0 || about) && (
                  <div data-page-line="" className="text-meta text-ink-3">
                    {stats.length > 0 && <Stats stats={stats} />}
                    {about}
                  </div>
                )}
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
      className="m-0 flex list-none flex-wrap items-center gap-x-2 gap-y-0.5 p-0"
    >
      {stats.slice(0, 3).map(([icon, value, word, content], i) => (
        <li key={`${i}-${icon}-${word ?? ""}`} className="inline-flex items-center gap-2">
          {i > 0 && (
            <span aria-hidden="true" className="text-ink-4">
              ·
            </span>
          )}
          <span>
            <b className="font-medium text-ink">{value}</b>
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

/** What Atlas noticed here, in one sentence, with at most two moves. With `ask`,
 * the sentence is a key to the page's ask. With `example`, the line's right end
 * offers that sentence in the cue's place. */
export function AtlasLine({
  text,
  acts = [],
  ask,
  askKey,
  example,
}: {
  text: ReactNode;
  acts?: readonly LineAct[] | undefined;
  ask?: LineKey | undefined;
  /** The key itself, for focus to come back to. */
  askKey?: Ref<HTMLButtonElement> | undefined;
  example?: LineExample | undefined;
}) {
  useSaid(
    example
      ? [
          {
            words: example.words,
            run: example.run,
            ...(example.spoken ? { spoken: example.spoken } : {}),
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
  if (!ask) {
    return (
      <div className="@container flex min-h-12 items-start gap-3">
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
      <div className={WORDS_BOX}>
        <button
          ref={askKey}
          type="button"
          onClick={ask.run}
          className="group relative -my-[13px] -mx-2 flex min-w-0 grow basis-auto rounded-[10px] px-2 py-[13px] text-left focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
        >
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
export function LineActs({
  acts,
  className,
}: {
  acts: readonly LineAct[];
  className?: string | undefined;
}) {
  const shown = acts.slice(0, 2);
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
  return (
    <div className={cn("flex items-center gap-1.5 max-[760px]:basis-full", className)}>
      {[...shown]
        .sort((a, b) => Number(!!b.primary) - Number(!!a.primary))
        .map((act, i) =>
          act.primary && typeof act.label === "string" ? (
            <Button key={i} variant="quiet" size="sm" data-line-act="" onClick={act.run}>
              {act.label}
            </Button>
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
  said?: string | undefined;
  id?: string | undefined;
  as?: "h2" | "h3" | "div" | undefined;
  count?: number | undefined;
  after?: ReactNode | undefined;
  /** "stopped": the `after` words, or with none the label's own, say Atlas is stopped. */
  tone?: "stopped" | undefined;
  className?: string | undefined;
  children: ReactNode;
}) {
  return (
    <Tag
      data-section-label=""
      className={cn("m-0 flex items-baseline gap-2 text-meta font-medium text-ink", className)}
    >
      <span id={id} className={tone === "stopped" && !after ? "font-medium text-ink" : undefined}>
        {children}
        {said && <span className="sr-only"> {said}</span>}
      </span>
      {after && (
        <span className={tone === "stopped" ? "font-medium" : "font-normal text-ink-3"}>
          {after}
        </span>
      )}
      {count !== undefined && " "}
      {count !== undefined && (
        <span data-label-count="" className="-ml-0.5 inline-flex items-baseline gap-1.5">
          <span aria-hidden="true" className="font-normal text-ink-3">
            ·
          </span>
          <span className="font-normal text-ink-3">{count}</span>
        </span>
      )}
    </Tag>
  );
}

export function Section({
  label,
  count,
  right,
  anchor,
  className,
  children,
}: {
  label: ReactNode;
  count?: number | undefined;
  right?: ReactNode | undefined;
  /** Its row in the app map (`atlas/ui_map.json`), which a link in Atlas's answer opens at. */
  anchor?: string | undefined;
  className?: string | undefined;
  children?: ReactNode | undefined;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      data-ui-anchor={anchor}
      className={cn("flex flex-col gap-3", className)}
    >
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <SectionLabel id={id} count={count}>
          {label}
        </SectionLabel>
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
  snug = false,
  panel,
  row: together,
}: {
  tabs: readonly TabSpec<K>[];
  current: K;
  onPick: (key: K) => void;
  label: string;
  /** The menu key's accessible name, when the tabs run past four. */
  moreLabel?: string | undefined;
  /** Past four tabs, fold the rest into one menu key; false draws every tab one line holds, and
   * folds only what would start a second line. */
  fold?: boolean | undefined;
  /** The id of the panel a tab shows, when the page draws one. */
  panel?: ((key: K) => string) | undefined;
  /** Segments 8 px each side of their word with no gap between them, so more fit one line (an
   * area's kinds in its 300 px right column). */
  snug?: boolean | undefined;
  /** Two groups drawn as one row share its key: the row's name. */
  row?: string | undefined;
}) {
  const row = useRef<HTMLDivElement>(null);
  const tray = useRef<HTMLDivElement>(null);
  const own = useId();
  const lamp = together ?? own;
  const fits = useFit(tray, row, fold ? [] : tabs.map((tab) => `${tab.label} ${tab.count ?? ""}`));
  const most = fold ? (tabs.length > SEGMENTS ? SEGMENTS - 1 : tabs.length) : fits;
  const shown = tabs.slice(0, most);
  const rest = tabs.slice(most);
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
      ref={tray}
      className="flex min-h-9 max-w-full flex-wrap items-center gap-0.5 self-start rounded-[10px] bg-paper-2"
    >
      <div
        ref={row}
        role="tablist"
        aria-label={label}
        onKeyDown={onKey}
        className={cn("flex flex-wrap", snug ? "gap-0" : "gap-0.5")}
      >
        {shown.map((tab, i) => {
          const on = tab.key === current;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={on}
              aria-controls={panel?.(tab.key)}
              data-ui-anchor={tab.anchor}
              tabIndex={on || ((inRest || nonePicked) && i === 0) ? 0 : -1}
              onClick={() => onPick(tab.key)}
              className={cn(SEGMENT, snug && "px-2", segmentLook(on))}
            >
              {on && <Lamp group={lamp} className="tab-key rounded-[10px]" />}
              {tab.icon && <Icon name={tab.icon} size="s" className="relative" />}
              <span className="relative">{tab.label}</span>
              {tab.count !== undefined && (
                <>
                  {" "}
                  <span
                    className={cn(
                      "relative top-px text-[11px]",
                      on ? "text-paper-2/70" : "text-ink-3",
                    )}
                  >
                    {tab.count}
                  </span>
                </>
              )}
              {tab.flag && (
                <>
                  <span className="sr-only">, {tab.flag}</span>
                  <FlagDot />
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
              className={cn(SEGMENT, segmentLook(!!inRest))}
            >
              {inRest && <Lamp group={lamp} className="tab-key rounded-[10px]" />}
              {/* As wide as the widest it may say, so choosing one never moves the tabs beside it. */}
              <span className="relative grid justify-items-center">
                <span className="col-start-1 row-start-1 flex items-center gap-1.5">
                  {inRest ? inRest.label : "More"}
                  {inRest?.count !== undefined && (
                    <span className="relative top-px text-[11px] text-paper-2/70">
                      {inRest.count}
                    </span>
                  )}
                  <Icon name="down" size="xs" className="-mr-1" />
                </span>
                {rest.map((tab) => (
                  <span
                    key={tab.key}
                    aria-hidden="true"
                    data-word={tab.label}
                    data-count={tab.count}
                    className="invisible col-start-1 row-start-1 flex h-0 items-center gap-1.5 overflow-hidden pr-4 before:content-[attr(data-word)] data-count:after:text-[11px] data-count:after:content-[attr(data-count)]"
                  />
                ))}
              </span>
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

/** The menu key past the tab it names: its chevron and the gap before it. */
const MORE_MARK = 26;

/** How many of a tray's tabs one line holds: all of them, until they start a second line; then as
 * many as leave room for the menu key at its widest, naming the longest tab it holds. Measured
 * before paint, and again when the tabs' words or the space around the tray change. */
function useFit(
  tray: RefObject<HTMLDivElement | null>,
  row: RefObject<HTMLDivElement | null>,
  words: readonly string[],
): number {
  const said = words.join("\n");
  const count = words.length;
  const [fit, setFit] = useState<{ of: string; width: number; most: number } | null>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const around = tray.current?.parentElement;
    if (!around || count === 0 || typeof ResizeObserver === "undefined") return;
    const sized = new ResizeObserver(() => setWidth(around.clientWidth));
    sized.observe(around);
    return () => sized.disconnect();
  }, [tray, count]);
  const known = fit?.of === said && fit.width === width ? fit.most : null;
  useLayoutEffect(() => {
    if (known !== null || !tray.current || !row.current) return;
    const segments = [...row.current.children].filter((c) => c instanceof HTMLElement);
    const first = segments[0];
    const wrapped = !!first && segments.some((c) => c.offsetTop > first.offsetTop + 4);
    let most = count;
    if (wrapped) {
      const wide = segments.map((segment) => segment.offsetWidth + 2);
      const room = tray.current.clientWidth;
      const taken = (n: number) =>
        wide.slice(0, n).reduce((sum, one) => sum + one, 0) +
        Math.max(...wide.slice(n), 0) +
        MORE_MARK;
      most = count - 1;
      while (most > 1 && taken(most) > room) most -= 1;
    }
    // eslint-disable-next-line react/set-state-in-effect -- the tabs' drawn widths are known only once drawn; read before paint, so no second line ever shows
    setFit({ of: said, width, most });
  }, [known, tray, row, count, said, width]);
  return known ?? count;
}

const SEGMENT =
  "relative inline-flex h-8 items-center gap-1.5 rounded-[10px] px-3 text-meta font-medium whitespace-nowrap data-[state=open]:bg-paper-3 data-[state=open]:text-ink max-[760px]:flex-[1_0_auto] max-[760px]:justify-center";

const segmentLook = (on: boolean) =>
  on
    ? "text-paper-2 transition-colors delay-75 duration-100"
    : "text-ink-3 hover:bg-paper-3 hover:text-ink";
/** Something behind this tab is the user's to do. */
const FlagDot = () => (
  <i
    aria-hidden="true"
    data-light="amber"
    className="relative size-[5px] rounded-full bg-(--light-dot)"
  />
);

/** An empty state: one line of what will appear here and, only if the user can cause it, one key
 * under it. On a page it stands at one height on the sheet, whatever is over it; `inline` keeps it
 * in the flow of a panel. */
export function Empty({
  title,
  icon,
  inline = false,
  children,
}: {
  title: ReactNode;
  /** What would be here, engraved over the line. */
  icon?: IconName | undefined;
  inline?: boolean;
  /** The one key, when the user can cause what will appear here. */
  children?: ReactNode;
}) {
  return (
    <div
      data-empty=""
      className={cn(
        "flex flex-col items-center gap-3 text-center",
        inline
          ? "py-6"
          : "pointer-events-none absolute inset-x-0 top-[max(46%,260px)] mx-auto w-max max-w-[min(440px,calc(100%-48px))] -translate-y-1/2 *:pointer-events-auto",
      )}
    >
      {icon && <Plate icon={icon} size="l" className="mb-1" />}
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
  busy?: boolean | undefined;
  /** An earlier read still shows: Atlas couldn't refresh it. */
  refresh?: boolean | undefined;
}) {
  useSaid([{ words: "Try again", run: onRetry, effect: "goes", doing: "Trying again" }]);
  const unreachable = useKeysWait();
  // Out of reach isn't this read's failure: it is said once, for the page (atlas-out.tsx).
  if (unreachable) return refresh ? null : <AtlasOutPart />;
  return (
    <p role="alert" data-read-failed="" className="m-0 flex flex-wrap items-center gap-x-3 gap-y-1">
      <span className="text-body font-medium text-ink">
        {refresh
          ? `Atlas couldn't refresh ${what}.`
          : `Atlas couldn't read ${what}. Nothing was changed.`}
      </span>
      <Button variant="ghost" size="sm" disabled={busy} onClick={onRetry}>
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
