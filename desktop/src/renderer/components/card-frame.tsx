// The one frame every card wears (approval, result, question, stuck, routine proposal, suggestion,
// promise), its parts in one order: the top line with its source and kind
// and about line, its pill and its time at the end (the pill its Grow/Save/Answer tag while it waits,
// else its state: working, done, failed or paused, closed, with one line of why under its heading,
// `CardStatePill`, `CardWhy`); its
// heading; a one-line sub;
// Details folding the exact request; its content; a rule box; its keys, the main key last and
// wearing its book's dot (`CardMainKey`); and a warning as a caption under the sheet. The lit one
// wears the dot light
// (docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md). The about line says where an
// Atlas card came from in a few words ("Weekly prospects routine", or the app item's app and short
// reference with Open to it: "Linear · ENG-92 · Open"); inside a chat the user's message is the
// context, so it isn't drawn. Settled in a chat, a card shrinks to its settled line
// whose toggle opens the whole card again, read-only.
import { useKeysWait, useShownReach } from "../store/reach";
import { NOT_SENT, REACH_WORDS } from "../../shared/reach";
import { after } from "../lib/timers";
import {
  type ComponentProps,
  createContext,
  Fragment,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
  type RefObject,
  use,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { atom } from "nanostores";
import { useComposeKey } from "../lib/compose-key";
import { cn } from "../lib/utils";
import { $arrived, $held, aim } from "../store/voice";
import { useStore } from "@nanostores/react";
import type { Book } from "./book-mark";
import { Icon, type IconName } from "./icon";
import { Button } from "./ui/button";
import { Keycap } from "./ui/keycap";
import { type Sayable, SayingBars, useSaid } from "./say";
import { ROVING_ROW } from "./use-roving-list";
import { WithoutLight, WORK_LIT } from "./lit-card";
import { prefersReducedMotion } from "../lib/reduced-motion";
import { teachKeyOnce } from "../store/taught";
import { CardFold, CardFoldScope, DetailsLayer, keepCardInView } from "./card-details";
export { type CardFoldState, CardFold, CardFolded, CardDetails } from "./card-details";
import { type SettledTone, CardStatePill } from "./card-state";
export {
  type CardStateTone,
  type CardState,
  type SettledTone,
  type PillWorth,
  pillSays,
  CardStatePill,
  CardWhy,
} from "./card-state";
import { type AboutOf, aboutLine } from "./card-about";
export { type CardFrom, type AboutOf, CardAboutOpen, aboutWords } from "./card-about";

const FRAME =
  "card-frame flex flex-col gap-2 rounded-[14px] bg-paper-2 text-body shadow-(--shadow-card)";

/** What a card is, as its top line names it; an approval card names its own kind or app. Work that
 * waits on the user's fix is never "Stuck" (the user, 2026-10-22): it reads Paused, or Reconnect or
 * Connect when the fix is an app. */
export const CARD_KIND = {
  stuck: "Paused",
  reconnect: "Reconnect",
  question: "Question",
  result: "Found",
  connect: "Connect",
  routine: "Routine",
  codingJob: "Coding job",
} as const;

const OWN_KINDS: ReadonlySet<string> = new Set([
  ...Object.values(CARD_KIND),
  "Sign-in",
  "Retry",
  "Check-in",
]);

const CardBook = createContext<Book | null>(null);
const CardShines = createContext<boolean | null>(null);

/** Cards drawn inside a list the arrows walk: each card's sheet is one of the list's stops. */
export const RovingCards = createContext(false);

const CardSayId = createContext<string | null>(null);

/** How a card open in place of its row closes back to it, as Escape does: drawn as the Close key on
 * that card's own top line, never on a card inside it. */
export const CardCloses = createContext<(() => void) | null>(null);
const HeadCloses = createContext<(() => void) | null>(null);

export function pressMainKey(event: KeyboardEvent<HTMLElement>, lit: boolean): void {
  if (event.repeat) return;
  if (
    event.key !== "Enter" ||
    !(event.metaKey || event.ctrlKey) ||
    event.altKey ||
    event.shiftKey ||
    !lit
  )
    return;
  const key = event.currentTarget.querySelector<HTMLButtonElement>(
    "[data-main-key]:not(:disabled)",
  );
  if (!key) return;
  event.preventDefault();
  key.click();
}

const onBody = (event: { target: EventTarget }) =>
  !(event.target instanceof Element && event.target.closest("button, a[href], [role='button']"));

// Never orange or red (docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md).
const MAIN_KEY = { grow: "yes", save: "save" } as const;

/**
 * The card's main key, rightmost in its keys, wearing its book's dot. `quiet` draws it quiet in the
 * same place and width while another key inside the card is the one black key. */
export function CardMainKey({
  quiet = false,
  ...props
}: Omit<ComponentProps<typeof Button>, "variant"> & { quiet?: boolean }) {
  const book = use(CardBook);
  const unlit = use(CardShines) === false;
  const unreachable = useKeysWait();
  return (
    <Button
      size="sm"
      keepWidth
      {...props}
      disabled={props.disabled || unreachable}
      data-main-key={quiet || unlit ? undefined : ""}
      variant={quiet || unlit ? "quiet" : book ? MAIN_KEY[book] : "primary"}
    />
  );
}

/** A settled card's line: "Salesforce · Allowed once · Move Acme to
 * Negotiation". */
export interface SettledLine {
  icon: IconName;
  /** The app or site it acted in, else its kind ("Email", "Question"). */
  source: string;
  outcome: string;
  tone: SettledTone;
  detail?: string;
  keys?: ReactNode;
}

/** The card's sheet. `id` makes it one the voice layer can light (`aimable` while it waits).
 * `settled` shrinks it to its settled line, the toggle there opening the card (its children). */
export function CardFrame({
  id,
  label,
  description,
  lit = false,
  book,
  aimable = false,
  compact = false,
  nested = false,
  roving = false,
  caption = [],
  settled,
  presses = true,
  children,
}: {
  presses?: boolean;
  id?: string;
  /** What a screen reader calls the card: its heading, the title it prints. */
  label: string;
  /** Said after its name: the engine's longer words for it, when they differ from the title. */
  description?: string;
  lit?: boolean;
  /** The book of the figure it shows, which tints the dot light and its main key's dot. */
  book?: Book | null;
  aimable?: boolean;
  compact?: boolean;
  /** Drawn inside an outer card (e.g. expanded in CardGroupView): flat inset, no shadow. */
  nested?: boolean;
  /** One of a list the arrows walk: the card takes Tab and shows its focus ring. */
  roving?: boolean;
  /** What to know before saying yes, as a caption under the sheet: the card's warning, never a
   * key's colour (the main key stays black). */
  caption?: readonly string[];
  settled?: SettledLine | null;
  children: ReactNode;
}) {
  const captionId = useId();
  const sayId = useId();
  const aboutId = useId();
  const about = !!description && description !== label;
  const inList = use(RovingCards);
  const arrived = useStore($arrived) === id && !!id;
  const shines = lit || arrived;
  // On a Work page the lit card is marked, not lit: its focus keeps its ring.
  const glows = shines && !use(WithoutLight);
  // Come back to after a close (Rule A.5): lit held, with no breath.
  const held = useStore($held) === id && arrived;
  const stop = roving || inList;
  const closes = use(CardCloses);
  if (settled)
    return (
      <SettledCard id={id} label={label} description={description} line={settled} compact={compact}>
        {children}
      </SettledCard>
    );
  const warned = caption.length > 0;
  const described = [about ? aboutId : "", warned ? captionId : "", shines ? sayId : ""]
    .filter((id) => id !== "")
    .join(" ");
  const describedBy = described === "" ? undefined : described;
  return (
    <div
      className={cn(
        "scroll-my-6 rounded-[14px]",
        glows && "dotlight",
        glows && held && "dotlight-held",
        glows && book && `dotlight-${book}`,
      )}
      {...(shines && !glows && WORK_LIT)}
      onPointerDown={aimable && id ? (event) => onBody(event) && aim(id) : undefined}
      onFocusCapture={aimable && id ? () => aim(id) : undefined}
      onKeyDown={(event) => pressMainKey(event, shines && presses)}
      data-card={id}
    >
      <section
        {...(stop && ROVING_ROW)}
        aria-label={label}
        tabIndex={id ? -1 : undefined}
        aria-current={shines ? "true" : undefined}
        aria-describedby={describedBy}
        className={cn(
          nested
            ? "card-frame flex flex-col gap-2 rounded-[10px] bg-paper p-3 text-body"
            : cn(FRAME, compact ? "rounded-[10px] p-3" : "px-4 pt-3.5 pb-3"),
          id && !stop && "outline-none",
          // Lit, its light is its focus mark: no outline round it while it holds focus, but
          // under forced colours or more contrast, where the light may not show, the outline is
          // drawn. Its keys, fields and rows keep their own.
          glows &&
            "focus-visible:outline-none contrast-more:focus-visible:outline-2 contrast-more:focus-visible:outline-solid forced-colors:focus-visible:outline-2 forced-colors:focus-visible:outline-solid",
        )}
      >
        <CardBook value={book ?? null}>
          <CardShines value={aimable ? shines : null}>
            <CardSayId value={shines ? sayId : null}>
              <CardCloses value={null}>
                <HeadCloses value={closes}>
                  <CardFoldScope>{children}</CardFoldScope>
                </HeadCloses>
              </CardCloses>
            </CardSayId>
          </CardShines>
        </CardBook>
      </section>
      {about && (
        <span id={aboutId} hidden>
          {description}
        </span>
      )}
      {warned && (
        <div id={captionId} className="mt-2 flex flex-col gap-1 px-1.5 text-meta text-warn">
          {caption.map((line) => (
            <p key={line} className="m-0 flex items-start gap-1.5">
              <Icon name="info" size="s" className="mt-0.5 flex-none" />
              <span>{line}</span>
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

function SettledCard({
  id,
  label,
  description,
  line,
  compact,
  children,
}: {
  id?: string;
  label: string;
  description?: string;
  line: SettledLine;
  compact: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const bodyId = useId();
  const aboutId = useId();
  const about = !!description && description !== label;
  const toggleOnLine = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target instanceof Element && event.target.closest("a, button")) return;
    if (window.getSelection()?.toString()) return;
    setOpen(!open);
  };
  return (
    <div className="scroll-my-6" data-card={id}>
      {about && (
        <span id={aboutId} hidden>
          {description}
        </span>
      )}
      <section
        aria-label={label}
        aria-describedby={about ? aboutId : undefined}
        tabIndex={id ? -1 : undefined}
        className={cn(
          "flex flex-col bg-paper-2 text-body shadow-(--shadow-edge) outline-none",
          open ? "rounded-[14px]" : "rounded-[10px]",
        )}
      >
        <div
          onClick={toggleOnLine}
          className="flex min-w-0 cursor-pointer items-center gap-2 px-3 py-2 text-meta"
        >
          <Icon name={line.icon} size="s" className="flex-none text-ink-2" />
          <span className="flex-none font-medium text-ink-2">{line.source}</span>
          <span aria-hidden="true" className="text-ink-3">
            ·
          </span>
          <span role="status" className="flex min-w-0 flex-1 items-center gap-2">
            <CardStatePill state={{ tone: line.tone, word: line.outcome }} />
            {line.detail && (
              <span title={line.detail} className="min-w-0 truncate text-ink-3">
                {line.detail}
              </span>
            )}
          </span>
          {line.keys && <span className="flex flex-none items-center gap-2">{line.keys}</span>}
          <button
            type="button"
            aria-expanded={open}
            aria-controls={bodyId}
            aria-label={open ? "Hide the card" : "Show the card"}
            onClick={() => setOpen(!open)}
            className="flex-none rounded-full p-0.5 text-ink-3 hover:text-ink"
          >
            <Icon
              name="down"
              size="s"
              className={cn(
                "transition-transform motion-reduce:transition-none",
                open && "rotate-180",
              )}
            />
          </button>
        </div>
        {open && (
          <div
            id={bodyId}
            className={cn(
              "flex flex-col gap-2 border-t border-hair-2",
              compact ? "p-3" : "px-4 pt-3 pb-3",
            )}
          >
            {children}
          </div>
        )}
      </section>
    </div>
  );
}

/** A card's kind word, never empty, so every top line names what its card is. */
export type KindWord<T extends string = string> = T extends "" ? never : T;

/** The card's top line, built here for every card: its icon, its
 * source and what it is (its kind word, always), where it came from (outside a chat: its routine,
 * its app item, else its origin's words, `ORIGIN_WORDS`), and at the end its pill (`tag`: its money
 * while it waits, `app/approvals/CategoryTag.tsx`, else its state, `CardStatePill`; `pillSays`
 * decides both). No card shows a time (the user, 2026-11-06). `meta`
 * says more of the kind where no about line does ("Atlas proposes"). */
export function CardHead<K extends string>({
  icon,
  source,
  kind,
  from,
  meta,
  tag,
}: {
  icon: IconName;
  /** The app or site it acts in ("Salesforce"), before its kind: "Salesforce · Auto Review". */
  source?: string;
  kind: KindWord<K>;
  /** Where the card came from, outside a chat; none inside one. */
  from?: AboutOf | null;
  meta?: ReactNode;
  tag?: ReactNode;
}) {
  const came = aboutLine(from?.about, from?.origin?.kind);
  const closes = use(HeadCloses);
  const said = came ?? (meta && <span className="min-w-0 truncate">{meta}</span>);
  // Atlas's own kind word shows only when nothing says where the work came from
  // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
  const named = source
    ? [source, kind].filter(Boolean).join(" · ")
    : came && OWN_KINDS.has(kind)
      ? ""
      : kind;
  return (
    <div
      data-card-top=""
      className="flex min-w-0 items-center gap-2 text-faint leading-4 text-ink-3"
    >
      <Icon name={icon} size="xs" className="flex-none text-ink-2" />
      {named && <span className="flex-none font-medium text-ink-2">{named}</span>}
      {named && said && <span aria-hidden="true">·</span>}
      {said}
      {(tag || closes) && (
        <span className="-my-1 ml-auto flex flex-none items-center gap-2">
          {tag}
          {closes && (
            <Button
              size="icon-xs"
              variant="ghost"
              aria-label="Close card"
              title="Close (Esc)"
              onClick={closes}
            >
              <Icon name="down" size="s" className="rotate-180" />
            </Button>
          )}
        </span>
      )}
    </div>
  );
}

export function CardHeading({ children }: { children: ReactNode }) {
  return <h3 className="m-0 text-row font-medium text-ink [overflow-wrap:anywhere]">{children}</h3>;
}

export function CardSub({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 text-meta leading-[18px] text-ink-3 [overflow-wrap:anywhere]">{children}</p>
  );
}

/** A rule on the card: the one Always allow would save ("Adding to your
 * Allow rules"), or the user's own Ask first rule that paused it, in the user's words, with its
 * key (`action`: Edit rule) after the words; a label alone says it all ("You asked for this"). */
export function CardRuleBox({
  label,
  action,
  children,
}: {
  label: string;
  action?: ReactNode;
  children?: ReactNode;
}) {
  const labelId = useId();
  return (
    <section
      aria-labelledby={labelId}
      className="flex flex-col gap-0.5 rounded-inset bg-paper px-3 py-2 text-meta text-ink-2 [overflow-wrap:anywhere]"
    >
      <span id={labelId} className="flex items-center gap-1.5 text-faint text-ink-3">
        <Icon name="shield" size="s" className="flex-none" />
        {label}
      </span>
      {action ? (
        <span className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <span className="min-w-0">{children}</span>
          {action}
        </span>
      ) : (
        children && <span>{children}</span>
      )}
    </section>
  );
}

/** What Atlas suggests the rep do next, on its own line under what happened, the same place on
 * every result card. Never a wait: what waits is a card of its own. */
export function CardYourMove({ children }: { children: ReactNode }) {
  return (
    <p className="m-0 flex flex-wrap items-baseline gap-2 text-body text-ink">
      <span className="shrink-0 rounded-full bg-paper-3 px-2 py-px text-label font-medium uppercase tracking-[0.06em] text-ink-2">
        Your move
      </span>
      <span className="min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]">{children}</span>
    </p>
  );
}

/**
 * How many cards on screen print their words now: a page's own cue is drawn only while this is 0.
 */
export const $printedCardWords = atom(0);

function CardSayWords({ say }: { say: readonly Sayable[] }) {
  const key = useComposeKey();
  const sayId = use(CardSayId);
  const shown = key
    ? say.filter((one) => one.run && !one.example && !one.clickOnly).slice(0, 3)
    : [];
  const prints = shown.length > 0;
  useLayoutEffect(() => {
    if (!prints) return;
    $printedCardWords.set($printedCardWords.get() + 1);
    return () => $printedCardWords.set($printedCardWords.get() - 1);
  }, [prints]);
  const [pulse] = useState(() => shown.length > 0 && !prefersReducedMotion() && teachKeyOnce());
  if (!key || !shown.length) return null;
  const { how, caps } = key;
  const words = shown.map((one) => one.words);
  return (
    <>
      {sayId && (
        <span id={sayId} hidden>
          {`Say ${words.length > 1 ? `${words.slice(0, -1).join(", ")} or ${words.at(-1)}` : words[0]}`}
        </span>
      )}
      <p
        data-card-say=""
        aria-hidden="true"
        className="m-0 flex flex-none items-center gap-x-1.5 text-faint whitespace-nowrap text-ink-3"
      >
        <span>{how}</span>
        {caps.map((cap) => (
          <Keycap key={cap} taught={pulse}>
            {cap}
          </Keycap>
        ))}
        <span>and say</span>
        {shown.map((one, i) => (
          <Fragment key={one.words}>
            {i > 0 && i === shown.length - 1 && (
              <span aria-hidden="true" className="hidden @min-[480px]:inline">
                or
              </span>
            )}
            <span
              className={cn(
                "font-medium whitespace-nowrap text-ink-2",
                i > 0 && "hidden @min-[480px]:inline",
              )}
            >
              “{one.words}”
              {i < shown.length - 2 && (
                <span className="hidden font-normal text-ink-3 @min-[480px]:inline">,</span>
              )}
            </span>
          </Fragment>
        ))}
      </p>
    </>
  );
}

/** The say hint's gap between its parts (`gap-x-1.5`), the foot's between its left and its keys
 * (`gap-x-4`), and the left's between its parts (`gap-3`), in px. */
const HINT_GAP_PX = 6;
const FOOT_GAP_PX = 16;
const LEFT_GAP_PX = 12;

/** Whether the foot `row`'s say hint takes a line of its own: when its words up to the first quoted
 * phrase don't fit beside the keys and the left's other parts. Measured as the row resizes. */
function useSayOnItsOwnLine(
  row: RefObject<HTMLDivElement | null>,
  {
    printing,
    said,
    menu,
    details,
  }: { printing: boolean; said: number; menu: ReactNode; details: boolean },
): boolean {
  const [ownLine, setOwnLine] = useState(false);
  useLayoutEffect(() => {
    const line = row.current;
    if (!printing || !line) return;
    const measure = () => {
      // No layout (jsdom): beside the keys.
      if (line.clientWidth === 0) return setOwnLine(false);
      const hint = line.parentElement?.querySelector<HTMLElement>("[data-card-say]");
      const keys = line.lastElementChild;
      const left = line.firstElementChild;
      if (!hint || !keys || !left) return;
      const width = (part: Element) => part.getBoundingClientRect().width;
      const all = [...hint.children];
      const upTo = all.findIndex((part) => part.textContent?.includes("“"));
      const lead = all.slice(0, upTo + 1);
      const first = lead.reduce((sum, part) => sum + width(part), HINT_GAP_PX * (lead.length - 1));
      const parts = [...left.children].filter((part) => !part.hasAttribute("data-say-slot"));
      const fixed = parts.reduce((sum, part) => sum + width(part), 0);
      const room =
        line.clientWidth - width(keys) - FOOT_GAP_PX - fixed - LEFT_GAP_PX * parts.length;
      setOwnLine(first > room);
    };
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(line);
    return () => seen.disconnect();
  }, [row, printing, said, menu, details]);
  return printing && ownLine;
}

/** The card's keys on the right and its "always"-type choices in a menu on the left; while lit, its
 * words beside the keys (`CardSayWords`). */
export function CardFoot({
  say,
  lit = false,
  card,
  menu,
  words,
  children,
}: {
  say?: readonly Sayable[];
  lit?: boolean;
  card?: string;
  menu?: ReactNode;
  /** Words the card registers itself, printed while lit, never registered here (a question's
   * options). */
  words?: readonly string[];
  children: ReactNode;
}) {
  const waiting = useSaid(lit ? (say ?? []) : [], card);
  const fold = use(CardFold);
  const details = !!fold && fold.count > 0;
  const detailsKey = useRef<HTMLButtonElement>(null);
  const unreachable = useKeysWait();
  const printed: readonly Sayable[] = unreachable
    ? []
    : say?.length || !words?.length
      ? (say ?? [])
      : words.map((w) => ({ words: w, run: () => undefined }));
  const row = useRef<HTMLDivElement>(null);
  const printing = lit && printed.length > 0;
  const ownLine = useSayOnItsOwnLine(row, { printing, said: printed.length, menu, details });
  const hintLine = (
    <div
      data-say-slot=""
      className={cn(
        "@container flex h-[30px] min-w-0 flex-wrap items-center overflow-hidden",
        ownLine ? "order-first w-full basis-full" : "w-0 grow",
      )}
    >
      <span aria-hidden="true" className="h-[30px] w-0 flex-none" />
      <CardSayWords say={printed} />
    </div>
  );
  return (
    <div className="mt-auto flex flex-col gap-2">
      <div
        ref={fold?.setPanel}
        id={fold?.id}
        hidden={!(fold?.open && details)}
        className="flex flex-col"
      />
      <div
        ref={row}
        className={cn(
          "flex flex-wrap justify-between gap-x-4 gap-y-2 pt-1",
          ownLine ? "items-end" : "items-center",
        )}
      >
        {waiting.length > 0 ? (
          <SayingBars waiting={waiting} className="min-w-0" />
        ) : menu || details || printing ? (
          <div
            className={cn("flex min-w-0 grow items-center gap-3", ownLine && "flex-wrap gap-y-1")}
          >
            {menu}
            {details && fold && fold.open && (
              <DetailsLayer onClose={() => fold.setOpen(false)} back={detailsKey} />
            )}
            {details && fold && (
              <button
                ref={detailsKey}
                type="button"
                aria-expanded={fold.open}
                aria-controls={fold.id}
                onClick={() => {
                  fold.setOpen(!fold.open);
                  if (!fold.open) keepCardInView(detailsKey.current);
                }}
                className="flex h-[30px] flex-none items-center gap-1 text-meta text-ink-3 hover:text-ink-2"
              >
                Details
                <Icon
                  name="down"
                  size="s"
                  className={cn(
                    "flex-none transition-transform motion-reduce:transition-none",
                    fold.open && "rotate-180",
                  )}
                />
              </button>
            )}
            {printing ? hintLine : null}
          </div>
        ) : (
          <span />
        )}
        <div className="ml-auto flex flex-none flex-wrap items-center gap-1.5">{children}</div>
      </div>
    </div>
  );
}

/** How long a press's own "Atlas can't be reached." stays on its card. */
export const PRESS_LINE_MS = 6_000;

/** A line the engine or the card's own keys answered with when something didn't go through. A lost
 * press says so for `PRESS_LINE_MS` or until the top bar shows its offline line. */
export function CardProblem({ children }: { children: ReactNode }) {
  const lost = children === REACH_WORDS.offline.askFailed || children === NOT_SENT;
  const offline = useShownReach() === "offline";
  const [spent, setSpent] = useState(false);
  const [wasLost, setWasLost] = useState(lost);
  if (wasLost !== lost) {
    setWasLost(lost);
    setSpent(false);
  }
  useEffect(() => (lost ? after(PRESS_LINE_MS, () => setSpent(true)) : undefined), [lost]);
  if (lost && (spent || offline)) return null;
  return (
    <p role="alert" className="m-0 text-meta font-medium text-ink">
      {children}
    </p>
  );
}
