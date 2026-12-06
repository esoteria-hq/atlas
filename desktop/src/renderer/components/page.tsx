// The page frame every page but Home and a session keeps (brand v5, from old Atlas
// apps/desktop/src/renderer/paper/page.tsx): the title said once (the top bar names a page only a
// level down), its few figures as one quiet line of words beside it, the Atlas line (one sentence
// of what Atlas noticed here, at most two moves) with the small live orb, then the body. No icon
// tile, no stat chips: a page's name and its numbers each appear once. Also the pieces pages
// share: a section with its label as its heading, a card the same way, a tab row, the empty state
// and the loading skeleton.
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

/** One stat chip: its icon, its figure or word, and the word after it ("3", "unread"). */
/** `content`: the word is the user's data (a meeting's time), not Atlas's own (R133). */
export type Stat = readonly [icon: IconName, value: ReactNode, word?: string, content?: boolean];

/** One of the Atlas line's moves (Try again, Do it). The quoted one, `primary` with words for
 * its label, is a say phrase: said, it does what `effect` says (store/say.ts). */
export interface LineAct extends SaidAs {
  label: ReactNode;
  run: () => void;
  /** The line's one ink key; the rest are quiet. */
  primary?: boolean;
}

/** The reading column (REDESIGN-R5 15.1): 760 px of content, centred in the pane, the title
 * included. Home draws its own frame with the same classes, so every reading page shares one
 * column. */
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
  /** Retired in brand v5 (no icon tile); kept so callers need not change. */
  icon?: IconName;
  /** A page that is one person draws its own head in place of the icon and title. */
  head?: ReactNode;
  /** The page draws its title itself, so the frame draws no head (Settings, in the column that
   * stays put while its sections scroll; an open document). */
  ownTitle?: boolean;
  stats?: readonly Stat[];
  /** The page's own keys at the head's right end (the Calendar's month arrows). */
  right?: ReactNode;
  /** The Atlas line, or the page's ask box standing in its place. */
  line?: ReactNode;
  /** The page ends in a foot box pinned to the bottom of the window. */
  docked?: boolean;
  /** `read`: one centred 760 px column (Needs you, Routines, What Atlas did, Documents, a person).
   * `wide`: the grid pages' frame (Calendar, Connectors, Rolodex, Settings). */
  measure?: "read" | "wide";
  className?: string;
  children?: ReactNode;
}) {
  // Two frames, one rule each (R23): a reading page is one centred 760 px column, title included;
  // a grid page keeps the wide frame, every title on the same left edge. Sections are 32 px apart.
  // Nothing here stretches a page's children, so a line only screen readers hear keeps its 1px and
  // never stands past the page's edge (main #285's case).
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

/** The page's figures as one line of words under the title ("10 people · $88,500 open deals"),
 * a short list a screen reader can count. Figures in ink, words in the third ink. */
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

/** Pressing the line asks about the page: `cue` says so at rest, after the Compose key ("Hold ⌥
 * Space and ask about your calendar"). `seen`: the words printed after "and", when the cue's own
 * words do not start with Ask ("Fix Marcus's page" is seen as "ask for a fix"). */
export interface LineKey {
  cue: string;
  seen?: string;
  run: () => void;
}

/** One sentence the page offers to ask (N1): printed at the line's right end,
 * said or clicked it starts a new chat with those words. */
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
  // The line is Atlas speaking on the page, not a box: the small live orb, the sentence, its moves,
  // on the page's own ground, no rule above or below it (R23). The sentence and the example share
  // one words box that wraps by itself (R48): the example sits at the right end of the sentence's
  // row when both fit there, else on its own row under the sentence, never costing it a line.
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
      {/* The orb and the sentence are one key; the example is the key's sibling in the words box,
          so it lines up with the sentence, not the orb. */}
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

/** The words box of the Atlas line (R48): the sentence wants its own one-line width and the
 * example its own; the browser puts the example beside the sentence when 12 px and the example
 * fit, else 4 px under it on the sentence's left edge. 13 px above and below make the line 48. */
const WORDS_BOX = "flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 py-[13px]";
/** The line's moves keep its right end, centred on the sentence's first row. */
const ACTS_ON_ROW = "flex-none self-start pt-[9px]";

/** The example, in the cue's look: the Compose key, "and ask", then the sentence, quoted, as a key
 * that asks it. Not drawn under 480 px of line; its phrase stays registered (R48). */
function LineExampleCue({ example }: { example: LineExample }) {
  const key = useComposeKey();
  // While something on the page is lit, its words are the one invitation: the line's example
  // keeps its room but is not drawn (R122, W10).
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
        // The app's least target is 24 px tall (S19): the key holds that height around its line.
        className="inline-flex min-h-6 items-center rounded-[6px] px-0.5 font-medium whitespace-nowrap text-ink-2 transition-[color,transform] duration-[120ms] ease-paper hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ink active:scale-[0.98]"
      >
        “{example.words}”
      </button>
    </span>
  );
}

/** The Atlas line's moves, two at most. Voice first: the line's main move is words to say after
 * the Compose key, and its key (quoted, quiet) is the fallback; no move is solid ink. Said, a
 * change waits out its Undo here, in the moves' place. */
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
            // The words to say are drawn as every cue's words are (R79): ink, weight 500, inside
            // their quotation marks, no surface; still a click, underlined under the pointer and
            // with focus.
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
            // R97: a line's act is a ghost text key, never an outlined pill.
            <Button key={i} variant="ghost" size="sm" onClick={act.run}>
              {act.label}
            </Button>
          ),
        )}
    </div>
  );
}

/** The one section label (R23): 12 px, weight 500, the third ink, its count after it in tabular
 * figures. The section puts 12 px between it and its first row. `after`: quiet words between the
 * label and the count (Needs you's "Atlas is stopped"). */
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
  /** Words read after the label and never drawn (Needs you's "ready for your yes"): inside the
   * label's own span, so they take no gap and the count's dot has 6 px on both sides (R84). */
  said?: string;
  id?: string;
  as?: "h2" | "h3" | "div";
  count?: number;
  after?: ReactNode;
  /** "stopped": the `after` words say Atlas is stopped, in ink at weight 500 behind the pause
   * mark (R59); the label's own word and the count keep their look. With no `after`, the label's
   * own words take that look (R70). */
  tone?: "stopped";
  className?: string;
  children: ReactNode;
}) {
  return (
    <Tag
      data-section-label=""
      className={cn("m-0 flex items-baseline gap-2 text-faint font-medium text-ink-3", className)}
    >
      {/* The section is named by its label alone; the count is read after it in the heading. With
          no `after` words, a stopped tone is the label's own (Home's Stopping Atlas, R70). */}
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
      {/* One way to write a count (R77): one dot, 6 px clear on both sides, then the number. The
          label's own 8 px gap less 2 makes the dot's left 6. */}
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

/** A section: its label is its heading, and names it for a screen reader. */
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

/** A paper card whose label is its heading, naming it for a screen reader (old Atlas
 * `.card.pad` with its `.lbl`). */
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
  /** A mark after its word that something there needs the rep, named for a screen reader. */
  flag?: string;
  /** Its row in the app map (`atlas/ui_map.json`), which a link in Atlas's answer opens at. */
  anchor?: string;
}

/** At most four segments (R24): past that, the first three and one menu key at the end, drawn as
 * a segment, holding the rest. */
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
  /** Past four tabs, fold the rest into one menu key; false draws every tab (an area's kinds,
   * `All` and four at most: FIX-SPEC-AREAS fix round, item 5). */
  fold?: boolean;
  /** Segments on one grey track, or keys apart with the picked one in ink (Connectors'
   * sections, ESO-429). */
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
  // A row beside another whose tab is picked (the Rolodex's people and its other pages) has none.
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
              // One Tab stop: the picked tab, or the first while the menu holds the picked one or
              // none is picked.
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
              {/* Something waiting there: said to a screen reader; its count shows in full ink. */}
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

/** A key apart (`look="keys"`): paper at rest, ink once picked. */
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

/** An empty state (REDESIGN-R5 10, R29): one line of what will appear here and, only if the user
 * can cause it, one key under it. No icon, no box, no second sentence. On a page it sits in the
 * first screen's upper third; `inline` keeps it in the flow of a panel. */
export function Empty({
  title,
  inline = false,
  children,
}: {
  /** Retired in R29 (no icon tile); kept so callers need not change. */
  icon?: IconName;
  /** The one line. */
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

/** A read that did not answer (REDESIGN-R5 10, R29): one line where the content would be, saying
 * what did not happen and what is safe, then Try again as ghost text. While the top bar says Atlas
 * is out of reach, Try again waits as every key does (R191), and the read goes again on its own
 * once Atlas is back. */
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
  // Voice first: "Try again", said, reads again too (never printed as a hint: P10).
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

/** Loading (REDESIGN-R5 10, R29): rows at their final height, one 12 px bar per text line,
 * breathing; drawn only after 300 ms, so a fast read never flashes. Still under reduced motion.
 * Never drawn over copy already showing: callers draw it only where nothing is. */
export function Skeleton({
  rows = 3,
  height = 44,
  lines: given,
  columns = 1,
}: {
  rows?: number;
  height?: 44 | 54 | 56;
  lines?: number;
  /** A grid of tiles (Connectors' nine). */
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

/** How long a read may take before its skeleton shows. */
export const SKELETON_AFTER_MS = 300;
