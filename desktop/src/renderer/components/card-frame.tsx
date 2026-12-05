// The one frame every card wears (approval, result, question, stuck, routine proposal, suggestion,
// promise), its parts in one order: the top line with its source and kind
// and about line, its pill and its time at the end (the pill its Grow/Save/Answer tag while it waits,
// else its state: working, done, failed or paused, closed, with one line of why under its heading,
// `CardStatePill`, `CardWhy`; .scratch/home-today-output/issues/05-card-state-in-the-pill.md); its
// heading; a one-line sub;
// Details folding the exact request; its content; a rule box; its keys, the main key last and
// wearing its book's dot (`CardMainKey`); and a warning as a caption under the sheet. The lit one
// wears the dot light (.scratch/card-system/spec.md decisions 3 and 4,
// docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md). The about line says where an
// Atlas card came from in a few words ("Weekly prospects routine", or the app item's app and short
// reference with Open to it: "Linear · ESO-92 · Open"); inside a chat the user's message is the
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

/** The kind words of Atlas's own work's cards, which its top line leaves out once it names where the
 * work came from: the card kinds, and the words a stuck card names its fix by (StuckCard's
 * `FIX_KIND`). */
const OWN_KINDS: ReadonlySet<string> = new Set([
  ...Object.values(CARD_KIND),
  "Sign-in",
  "Retry",
  "Check-in",
]);

/** The book of the figure the card shows, which its main key's dot follows. */
const CardBook = createContext<Book | null>(null);
/** Whether the waiting card around a main key holds the light; null outside one that can (R189:
 * anything waiting and unlit draws its main key quiet, in the same place and width). */
const CardShines = createContext<boolean | null>(null);

/** Cards drawn inside a list the arrows walk (Needs you's open card, Home's): each card's sheet
 * is one of the list's stops, as `roving` makes it. */
export const RovingCards = createContext(false);

/** The id the lit card's description names: its printed words, said in full (R28). */
const CardSayId = createContext<string | null>(null);

/** How a card open in place of its row closes back to it (a need, a routine suggestion), as
 * Escape does: given by the list that opened it, and drawn as the Close card key on the top line
 * of that card alone, never on a card inside it (a card group's parts). */
export const CardCloses = createContext<(() => void) | null>(null);
/** The close this card's own top line draws (`CardCloses`, taken by its frame). */
const HeadCloses = createContext<(() => void) | null>(null);

/** ⌘Return anywhere in the lit card presses its main key, exactly as a click on it does
 * (REDESIGN-R5 3.3); a disabled main key stays put, and an unlit card takes nothing. A held chord's
 * repeats press nothing, so it never lands on the card that takes the keyboard's place next (R39). */
export function pressMainKey(event: KeyboardEvent<HTMLElement>, lit: boolean): void {
  if (event.repeat) return;
  if (event.key !== "Enter" || !event.metaKey || !lit) return;
  const key = event.currentTarget.querySelector<HTMLButtonElement>(
    "[data-main-key]:not(:disabled)",
  );
  if (!key) return;
  event.preventDefault();
  key.click();
}

/** Whether a press landed on a card's body, not on one of its keys or links. */
const onBody = (event: { target: EventTarget }) =>
  !(event.target instanceof Element && event.target.closest("button, a[href], [role='button']"));

/** Each book's main key: black with the worth's dot, cobalt for Grow and oxblood for Save; plain
 * black without a figure. Never orange or red (`docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md`). */
const MAIN_KEY = { grow: "yes", save: "save" } as const;

/** The card's main key, rightmost in its keys, wearing its book's dot. `quiet` while another key
 * inside it is the one black key (a card group's open letter, R148): the same key in the same
 * place, its resting width kept, drawn quiet and not the main key. */
export function CardMainKey({
  quiet = false,
  ...props
}: Omit<ComponentProps<typeof Button>, "variant"> & { quiet?: boolean }) {
  const book = use(CardBook);
  // R189: a waiting card that does not hold the light draws its key quiet, the same key in the same
  // place; the light and the black key move together.
  const unlit = use(CardShines) === false;
  // Atlas can't be reached (R31): every main key waits, keeping its width; the card stays readable.
  // From 2 s out of reach, with the top bar's line (RN2, R191); a press is never queued or replayed.
  const unreachable = useKeysWait();
  // Pressed only by a fresh press: the window's fresh-press guard (fresh-press-guard.ts) refuses a
  // held key's repeats and a Space let go here that went down elsewhere.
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
  /** The pill's words: Allowed once, Sent, Denied, Expired… */
  outcome: string;
  tone: SettledTone;
  /** A few words after the pill: what it did, or why it didn't. */
  detail?: string;
  /** What the user can still do with it, on the line itself: Open in Gmail. */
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
  roving = false,
  caption = [],
  settled,
  presses = true,
  children,
}: {
  /** Command-Return presses its main key while it is lit; a card group's never does (R83). */
  presses?: boolean;
  id?: string;
  /** What a screen reader calls the card: its heading, the title it prints (R120, D-b2). */
  label: string;
  /** Said after its name: the engine's longer words for it, when they differ from the title. */
  description?: string;
  lit?: boolean;
  /** The book of the figure it shows, which tints the dot light and its main key's dot. */
  book?: Book | null;
  aimable?: boolean;
  compact?: boolean;
  /** One of a list the arrows walk (`use-roving-list.ts`): the card takes Tab and shows its focus
   * ring. */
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
  // Lit because it was open as Needs you first showed (N6): lit as a picked card is.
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
    // The dot light sits on a wrapper so its dots show only around the card, never through it;
    // brought into view with room around it, clear of the chat's composer and the page's top.
    <div
      className={cn(
        "scroll-my-6 rounded-[14px]",
        glows && "dotlight",
        glows && held && "dotlight-held",
        glows && book && `dotlight-${book}`,
      )}
      {...(shines && !glows && WORK_LIT)}
      // R194: hover never moves the light (the black key, the say line and a spoken yes go with
      // it). Focus moves it (a click, Tab or an arrow), and so does a press on the card's body; a
      // press on one of its keys acts as a click always has.
      onPointerDown={aimable && id ? (event) => onBody(event) && aim(id) : undefined}
      onFocusCapture={aimable && id ? () => aim(id) : undefined}
      onKeyDown={(event) => pressMainKey(event, shines && presses)}
      data-card={id}
    >
      {/* A card with an id takes focus when a notice opens it (ApprovalsPage). */}
      <section
        {...(stop && ROVING_ROW)}
        aria-label={label}
        tabIndex={id ? -1 : undefined}
        // Lit, it is the current one, and its description says the words it prints (never
        // meaning by sight alone; REDESIGN-R5 13).
        aria-current={shines ? "true" : undefined}
        aria-describedby={describedBy}
        className={cn(
          FRAME,
          compact ? "rounded-[10px] p-3" : "px-4 pt-3.5 pb-3",
          id && !stop && "outline-none",
          // Lit, its light is its focus mark (R83): no outline round it while it holds focus, but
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
      {/* Beside the card, not in it: the card's own words never repeat its summary. */}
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

/** A settled card: its line, and the whole card under it once the user opens it. A click anywhere
 * on the line but its keys opens or shuts it; the chevron is the key a keyboard reaches. */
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
              // One line however narrow the chat: cut short, its whole words on hover.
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

/** A card's kind word: never empty (`KindWord` takes no ""), so every top line names what its card
 * is. */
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
  // Atlas's own work's kind word ("Question", "Found") shows only when nothing names where the work
  // came from (`meta` says more of the kind, not where it came from); an app's name ("Email",
  // "Slack") is where the card acts and always stays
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

/** What the card is: Atlas's heading for it. */
export function CardHeading({ children }: { children: ReactNode }) {
  return <h3 className="m-0 text-row font-medium text-ink [overflow-wrap:anywhere]">{children}</h3>;
}

/** The card's one-line summary under its title: on a permission card, the change it asks to
 * make ("Move the Acme opportunity from Proposal to Negotiation"). */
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

/** The lit card's words, beside the key: shown, never registered (CardFoot's useSaid does that).
 * At most three, in the order the card gives them: "Hold ⌥ Space and say “Send”, “Make it shorter”
 * or “Not now”". Under 480px of room (its slot is the container) only the first shows:
 * "Hold ⌥ Space and say “Send”". */
/** How many cards on screen print their words now (R82): a page's own cue ("Show me the next one")
 * is drawn only while this is 0, so the screen invites once. */
export const $printedCardWords = atom(0);

function CardSayWords({ say }: { say: readonly Sayable[] }) {
  const key = useComposeKey();
  const sayId = use(CardSayId);
  // With no key that reaches Atlas there is nothing to say: the card's own keys stay.
  const shown = key
    ? say.filter((one) => one.run && !one.example && !one.clickOnly).slice(0, 3)
    : [];
  const prints = shown.length > 0;
  // Counted before paint, so the page's cue and the card's are never on one frame together.
  useLayoutEffect(() => {
    if (!prints) return;
    $printedCardWords.set($printedCardWords.get() + 1);
    return () => $printedCardWords.set($printedCardWords.get() - 1);
  }, [prints]);
  // The first time a lit card prints its words on this computer, its keycaps pulse once; never
  // again, and not under reduced motion (R30).
  const [pulse] = useState(() => shown.length > 0 && !prefersReducedMotion() && teachKeyOnce());
  if (!key || !shown.length) return null;
  const { how, caps } = key;
  const words = shown.map((one) => one.words);
  return (
    <>
      {/* The card's description: every phrase, though a narrow slot prints only the first. */}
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

/** The card's keys, on the right, and its "always"-type choices in a menu on the left (`menu`, a
 * draft's Needs approval). While it is lit it says its words beside the keys, on their line, so
 * the hint costs no room (`CardSayWords`); while a said word waits out its Undo, that bar shows on
 * the left. */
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
  // Out of reach, the card's keys are disabled and so are its words: it prints none (R82), from the
  // same moment as its keys (RN2, R191).
  const unreachable = useKeysWait();
  const printed: readonly Sayable[] = unreachable
    ? []
    : say?.length || !words?.length
      ? (say ?? [])
      : words.map((w) => ({ words: w, run: () => undefined }));
  // The words sit beside the keys while their first phrase fits there; where it does not (a draft
  // with its menu and Details, R82), they take a line of their own over the keys, never none.
  const row = useRef<HTMLDivElement>(null);
  const [ownLine, setOwnLine] = useState(false);
  const printing = lit && printed.length > 0;
  useLayoutEffect(() => {
    const line = row.current;
    if (!printing || !line) return setOwnLine(false);
    const measure = () => {
      // No layout (a test's document): beside the keys, as drawn before.
      if (line.clientWidth === 0) return setOwnLine(false);
      const hint = line.parentElement?.querySelector<HTMLElement>("[data-card-say]");
      const keys = line.lastElementChild;
      const left = line.firstElementChild;
      if (!hint || !keys || !left) return;
      const width = (part: Element) => part.getBoundingClientRect().width;
      // The first phrase alone is what the slot must hold (a narrow slot prints only it): the
      // lead, the keycaps, "and say" and the first quoted words, 6 px apart.
      const all = [...hint.children];
      const upTo = all.findIndex((part) => part.textContent?.includes("“"));
      const lead = all.slice(0, upTo + 1);
      const first = lead.reduce((sum, part) => sum + width(part), 6 * (lead.length - 1));
      const parts = [...left.children].filter((part) => !part.hasAttribute("data-say-slot"));
      const fixed = parts.reduce((sum, part) => sum + width(part), 0);
      // 12 px between the left group's items, 16 px between it and the keys.
      const room = line.clientWidth - width(keys) - 16 - fixed - 12 * parts.length;
      setOwnLine(first > room);
    };
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(line);
    return () => seen.disconnect();
  }, [printing, printed.length, menu, details]);
  const hintLine = (
    <div
      data-say-slot=""
      className={cn(
        "@container flex h-[30px] min-w-0 flex-wrap items-center overflow-hidden",
        // On a line of its own it stays the same element (its keycaps' one pulse is kept): the
        // group wraps and the words go first, over the menu and Details, the keys beside those.
        ownLine ? "order-first w-full basis-full" : "w-0 grow",
      )}
    >
      <span aria-hidden="true" className="h-[30px] w-0 flex-none" />
      <CardSayWords say={printed} />
    </div>
  );
  return (
    // mt-auto: in a card stretched to a taller neighbour's height (Routines' suggestions), the
    // keys sit at its foot; a card as tall as its content has no room for it to take.
    <div className="mt-auto flex flex-col gap-2">
      {/* Folded fields open here, under the card's body and over its keys: nothing above moves. */}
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
            {/* Zero wide, so the hint never pushes the keys to a line of their own; one key-line
                tall and clipped, so further phrases wider than the room left wrap out of sight
                whole (after the empty first item). A container, so the hint fits the room this
                slot has, as a page line's ask cue does (F20), not the window's width: under 480px
                the hint is its first phrase ("Hold ⌥ Space and say “Book”", about 211px); from
                480px, which holds the longest three-phrase hint (346px) with the keys clear of it,
                all of them. */}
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

/** How long a press's own "Atlas can't be reached." stays on its card (R206). */
export const PRESS_LINE_MS = 6_000;

/** A line the engine or the card's own keys answered with, when something didn't go through. A
 * press that failed because Atlas can't be reached says so for `PRESS_LINE_MS`, or until the top
 * bar shows its offline line, whichever comes first: the loss is the bar's to say from then on
 * (R206, WALK-B1 W2). A card's decision that never left the window says it in its own words
 * (`NOT_SENT`) and goes on the same clock. */
export function CardProblem({ children }: { children: ReactNode }) {
  const lost = children === REACH_WORDS.offline.askFailed || children === NOT_SENT;
  const offline = useShownReach() === "offline";
  // Whether the line has stayed its time; a line that comes again (another words, then this one)
  // starts its time again.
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
