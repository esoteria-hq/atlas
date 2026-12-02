// The sheet above the capsule (old Atlas AssistPill.tsx; FIX-SPEC-PILL P7): Compose's answer
// written out a word at a time as markdown, the card it drafted to decide, its questions, the answer
// a follow-up press replies to, faded, and a meeting's offer to record (MeetingViews.tsx). Content
// first, its keys at the foot in the window's grammar (the main key last, one printed invitation),
// type to read at 15px. Never the user's own words as they're heard: those land where they're
// typed. While a card waits, the sheet is the lit thing.
import {
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { nextFrame } from "../../lib/timers";
import type { CapsuleCard, CapsuleQuestion, CapsuleView } from "../../../preload/bridge";
import { AnswerVisual } from "../../components/answer-visual/AnswerVisual";
import { timeOptionsOf } from "../../../shared/time-options";
import { MeetingOffer } from "./MeetingViews";
import { TimeCard } from "./TimeCard";
import { useReveal } from "./reveal";
import { SheetMarkdown } from "./sheet-markdown";
import {
  Caps,
  CloseKey,
  CopyKey,
  DoorKey,
  Invite,
  SeenRowView,
  TimeLeft,
  useCopyTick,
} from "./sheet-parts";
import { useSheetWidth } from "./sheet-width";
import type { Shown } from "./stage";

type Answer = Extract<CapsuleView, { kind: "answer" }>;
type Questions = Extract<CapsuleView, { kind: "questions" }>;
type Review = Extract<CapsuleView, { kind: "review" }>;

/** The narrowest a sheet is: a shade wider than the capsule. */
const ANSWER_LEAST_PX = 336;
/** How much more than its cap a body holds before its foot fades to say it scrolls (P40). */
const MORE_PX = 8;
/** The sheet's reading clock shows in its last seconds: this long. */
const LAST_MS = 5_000;

/** What the sheet shows for `view`, or nothing (the capsule alone). */
export function Sheet({ view }: { view: Shown }) {
  switch (view.kind) {
    case "meeting-offer":
      return <MeetingOffer view={view} />;
    case "answer":
      // A new answer remounts, so it is written out again from its first word.
      return <AnswerView key={view.text} {...view} />;
    case "questions":
      // New questions remount the view, so nothing chosen carries over.
      return <QuestionsView key={JSON.stringify(view.questions)} {...view} />;
    case "review":
      return <ReviewView {...view} />;
    case "listening":
      return <>{view.under && <Held text={view.under} tallest={view.sheetTallest} />}</>;
    // These are the capsule's own line (Capsule.tsx), with no sheet above it: Atlas at work says
    // so in the bar (FIX-SPEC-PILL P3).
    case "working":
    case "done":
    case "meeting-check-in":
    case "notice":
      return null;
  }
}

/** Tells main the user is reading the sheet (the pointer in it, or text selected), so its clock
 * stops (P7); returns the sheet's handlers. */
function useReading() {
  const pointerIn = useRef(false);
  const held = useRef(false);
  const tell = (now: boolean) => {
    if (held.current === now) return;
    held.current = now;
    window.atlas.capsule.act({ kind: "reading", held: now });
  };
  const selected = () => Boolean(window.getSelection()?.toString().trim());
  return {
    onPointerEnter: () => {
      pointerIn.current = true;
      tell(true);
    },
    onPointerLeave: () => {
      pointerIn.current = false;
      tell(selected());
    },
    onMouseUp: () => tell(pointerIn.current || selected()),
  };
}

/** The sheet's frame: as wide as its words between 336px and the display's widest, never taller
 * than the display allows (its body scrolls), and lit while a card in it waits. */
function SheetFrame({
  kind,
  children,
  widest,
  tallest,
  lit,
  settled,
  litFor,
  sheet,
  measured,
  mirror,
  writing,
}: {
  kind: string;
  children: ReactNode;
  widest?: number;
  tallest?: number;
  lit?: "ink" | "grow" | "save";
  /** A click back in the user's app settled it (P22). */
  settled?: boolean;
  /** The card the light is for: a new card breathes afresh, the same card never restarts it. */
  litFor?: string;
  sheet?: RefObject<HTMLDivElement | null>;
  /** The words the sheet is sized to, measured by `mirror`. */
  measured?: string;
  mirror?: RefObject<HTMLSpanElement | null>;
  /** Its words are still being written out: the window keeps the room it may grow into. */
  writing?: boolean;
}) {
  const reading = useReading();
  return (
    <div className="sheet-wrap" data-lit={lit}>
      {lit && <span key={litFor} className="sheet-light" aria-hidden="true" />}
      <div
        className="sheet"
        data-kind={kind}
        data-lit={lit}
        data-settled={settled || undefined}
        data-writing={writing || undefined}
        ref={sheet}
        style={{
          ...(widest && { maxWidth: `${widest}px` }),
          ...(tallest && { maxHeight: `${tallest}px` }),
        }}
        {...reading}
      >
        {mirror && (
          <span className="sheet-mirror" data-line={measured} ref={mirror} aria-hidden="true" />
        )}
        {children}
      </div>
    </div>
  );
}

/**
 * The answer, written out a word at a time as markdown, then its line and card, then the foot. The
 * window never takes the keyboard, so ⌘C can't reach it: letting go of a selection copies it
 * instead (old Atlas, select = copy).
 */
function AnswerView({
  text,
  insertable,
  line,
  card,
  retry,
  app,
  closesAt,
  openable,
  settled,
  askMore,
  seen,
  connect,
  visual,
  bigger,
  sheetWidest,
  sheetTallest,
}: Answer) {
  const shown = useReveal(text);
  // A verify run's answer-to-paint timing (P25): the first frame the whole answer is on the sheet.
  const whole = shown === text;
  useEffect(() => {
    if (!whole) return;
    return nextFrame(() => window.atlas.capsule.act({ kind: "painted", view: "answer" }));
  }, [whole]);
  // Sized to the whole answer from its first word: the sheet then grows only upward as words come.
  const { sheet, mirror } = useSheetWidth(text, ANSWER_LEAST_PX, sheetWidest);
  const copy = useCopyTick();
  const body = useRef<HTMLDivElement>(null);
  const [overflows, setOverflows] = useState(false);
  // More below the cut (P40): the body's foot fades while it overflows and is not at its end.
  const [more, setMore] = useState(false);
  const measure = () => {
    const element = body.current;
    if (!element) return;
    const over = element.scrollHeight > element.clientHeight + 1;
    setOverflows(over);
    // Only a body with more to read than a few pixels fades: a card that grazes its cap by its
    // keycaps' edge does not (capture i2 faded a card's invitation).
    setMore(
      element.scrollHeight - element.clientHeight > MORE_PX &&
        element.scrollTop + element.clientHeight < element.scrollHeight - 1,
    );
  };
  useLayoutEffect(measure, [shown]);
  // Measured again whenever the body's box changes: a sheet that came up while its window was
  // still small (the window grows to what the page reports) must not keep a fade it no longer
  // needs (capture i2 kept one on every card).
  useLayoutEffect(() => {
    const element = body.current;
    if (!element) return;
    const resized = new ResizeObserver(() => measure());
    resized.observe(element);
    return () => resized.disconnect();
  }, []);
  const copySelection = () => {
    const selected = window.getSelection()?.toString() ?? "";
    if (!selected.trim()) return;
    window.atlas.capsule.act({ kind: "copy", text: selected });
    copy.tick();
  };
  // Only a card this press drafted is lit (P-R197): the light, the black key and the say line
  // travel together, and an unasked card's yes needs a click.
  const waiting = card?.waiting && card.asked ? card : null;
  // The foot's left holds one thing, by precedence (P38): Connect, the Tab hint, the ask-more
  // hint, else the look.
  const lookInFoot =
    seen !== undefined && !seen.act && !card && !connect && !insertable && !askMore && !retry;
  return (
    <SheetFrame
      kind="answer"
      sheet={sheet}
      measured={text}
      mirror={mirror}
      widest={sheetWidest}
      tallest={sheetTallest}
      lit={waiting ? (waiting.book ?? "ink") : undefined}
      litFor={waiting?.id}
      settled={settled}
      writing={!whole}
    >
      {/* Atlas's own small visual, first (P23): the figure is the answer, the words explain it. */}
      {visual && <AnswerVisual visual={visual} />}
      <div
        className="sheet-body"
        ref={body}
        data-more={more || undefined}
        onScroll={measure}
        onMouseUp={copySelection}
      >
        {text && (
          <article aria-label="Atlas's answer">
            <SheetMarkdown text={shown} className="sheet-text" />
          </article>
        )}
        {line && <p className="sheet-line">{line}</p>}
        {card && <DraftedCard card={card} />}
        {connect && <p className="sheet-line">{connect.why}</p>}
      </div>
      {/* The look (P17, P38): in the foot's left when nothing else takes it, else its own row
          above the foot; a row with Allow (P18) always its own. */}
      {seen && !lookInFoot && <SeenRowView seen={seen} />}
      {!card && (
        <div className="sheet-foot">
          <span className="sheet-foot-start">
            {connect && (
              <button
                type="button"
                className="sheet-key-words"
                onClick={() => window.atlas.capsule.act({ kind: "connect" })}
              >
                {`Connect ${connect.name}`}
              </button>
            )}
            {insertable && !connect && (
              <span className="sheet-puts">
                <Caps caps={["Tab"]} />
                <span>{app ? `puts it in ${app}` : "puts it in"}</span>
              </span>
            )}
            {retry && (
              <button
                type="button"
                className="sheet-key-words"
                aria-label="Retry dictation"
                disabled={retry === "working"}
                onClick={() => window.atlas.capsule.act({ kind: "retry-dictation" })}
              >
                {retry === "working" ? "Retrying…" : "Retry dictation"}
              </button>
            )}
            {/* Taught three times (P22): how to ask more, this sheet's one invitation, only with
                no Tab hint. */}
            {askMore && !insertable && !retry && !connect && <Invite then="to ask more" />}
            {lookInFoot && <SeenRowView seen={seen} />}
            {openable && (overflows || bigger) && (
              <button
                type="button"
                className="sheet-key-words"
                onClick={() => window.atlas.capsule.act({ kind: "open-in-atlas" })}
              >
                Open in Atlas
              </button>
            )}
          </span>
          <span className="sheet-actions">
            {/* One door, never two (P47): the glyph while the answer fits, else the text key. */}
            {openable && !overflows && !bigger && <DoorKey />}
            {text && <CopyKey ticking={copy.ticking} onCopied={copy.tick} />}
            <CloseKey />
          </span>
        </div>
      )}
      {/* One hairline, never two (REVIEW-1-3 F3): while a confirm's clock runs, it is the one. */}
      {closesAt !== undefined && !card?.confirm && (
        <TimeLeft key={closesAt} endsAt={closesAt} waitMs={LAST_MS} hairline />
      )}
    </SheetFrame>
  );
}

/** What the card's invitation says after the key, in the key's own words (P44): its yes for a card
 * this press drafted, only "Not now" for one only a click approves; null for a card the press did
 * not draft, which is not lit and invites nothing (P-R197). The window's grammar. */
export function cardInviteWords(card: CapsuleCard): string | null {
  if (!card.asked) return null;
  return card.clickOnly ? "and say “Not now”" : `and say “${card.yes}”`;
}

/**
 * The card the press drafted (or "what needs me?" brought), decided where the user is (Akash
 * 2026-10-10): its summary with its figure, then Not now and its main key last (its yes, or Open in
 * Needs you for a card only a click approves), the one invitation under them, and once decided
 * what became of it. While a spoken yes is being confirmed (N6, engine ask 1), the engine's
 * question replaces the keys, with "yes" to say and its clock.
 */
function DraftedCard({ card }: { card: CapsuleCard }) {
  const decide = (decision: "approve" | "not_now") =>
    window.atlas.capsule.act({ kind: "decide", card: card.id, decision });
  const sayable = !card.clickOnly && card.asked;
  // A card the press did not draft is drawn unlit (P-R197): its yes the window's quiet key, in the
  // same place, decided by a click; nothing invites a word to it.
  const lit = card.waiting && card.asked;
  const invite = cardInviteWords(card);
  // Atlas out of reach for 2 s: the keys wait in place, as the window's main keys do, and nothing
  // is invited (P-R202).
  const waits = card.unreached === true;
  const describedBy = useId();
  return (
    <div
      role="group"
      className="sheet-card"
      aria-label={card.summary}
      aria-describedby={card.waiting ? describedBy : undefined}
      aria-current={lit || undefined}
    >
      {card.waiting && (
        <span id={describedBy} hidden>
          {!card.asked
            ? `Click ${card.yesKey ?? card.yes} or Not now`
            : sayable
              ? `Say ${card.yes} or Not now`
              : "Say Not now"}
        </span>
      )}
      <p className="sheet-summary-row">
        <span className="sheet-text sheet-summary">{card.summary}</span>
        {card.figure && (
          <span className="sheet-figure" data-book={card.book ?? undefined}>
            {card.figure}
          </span>
        )}
      </p>
      {card.outcome && <p className="sheet-line">{card.outcome}</p>}
      {/* The confirm (P-R204, R178): the engine's question above the keys, which stay (a click is
          the yes at once); its one invitation says "yes"; its clock is the sheet's hairline. */}
      {card.waiting && card.confirm && (
        <p className="sheet-text sheet-question-asked">{card.confirm.question}</p>
      )}
      {card.waiting && card.confirm && (
        <TimeLeft
          key={card.confirm.endsAt}
          endsAt={card.confirm.endsAt}
          waitMs={card.confirm.waitMs}
          hairline
        />
      )}
      {card.waiting && (
        <div className="sheet-foot sheet-foot-card">
          <span className="sheet-keys">
            <button
              type="button"
              className="sheet-key-words"
              disabled={waits}
              onClick={() => decide("not_now")}
            >
              Not now
            </button>
            {card.clickOnly ? (
              <button
                type="button"
                className="sheet-act"
                data-main-key={lit ? "" : undefined}
                data-quiet={lit ? undefined : ""}
                disabled={waits}
                onClick={() => window.atlas.capsule.act({ kind: "open-approvals", card: card.id })}
              >
                Open in Needs you
              </button>
            ) : (
              <button
                type="button"
                className="sheet-act"
                data-main-key={lit ? "" : undefined}
                data-quiet={lit ? undefined : ""}
                disabled={waits}
                onClick={() => decide("approve")}
              >
                {card.yesKey ?? card.yes}
              </button>
            )}
          </span>
          {!waits && card.confirm && <Invite then="and say “yes”" />}
          {!waits && !card.confirm && invite && <Invite then={invite} />}
        </div>
      )}
    </div>
  );
}

/** What a press heard, held for the user's Send: their words as they will go, then Close and
 * Send, and Esc that drops it. Nothing goes until they send it. */
function ReviewView({ words, sheetWidest, sheetTallest }: Review) {
  return (
    <SheetFrame kind="review" widest={sheetWidest} tallest={sheetTallest}>
      <div className="sheet-body">
        <p className="sheet-text">{words}</p>
      </div>
      <div className="sheet-foot sheet-foot-card">
        <span className="sheet-keys">
          <CloseKey />
          <button
            type="button"
            className="sheet-act"
            data-main-key=""
            onClick={() => window.atlas.capsule.act({ kind: "send" })}
          >
            Send
          </button>
        </span>
        <p className="sheet-invite" aria-hidden="true">
          <Caps caps={["esc"]} />
          <span>to drop it</span>
        </p>
      </div>
    </SheetFrame>
  );
}

/** The answer a follow-up press replies to, kept above it, faded and inert, with no foot; never
 * taller than the display allows (its body scrolls). */
function Held({ text, tallest }: { text: string; tallest?: number }) {
  return (
    <div className="sheet-wrap">
      <div
        className="sheet"
        data-kind="answer"
        data-held=""
        style={tallest ? { maxHeight: `${tallest}px` } : undefined}
      >
        <div className="sheet-body">
          <SheetMarkdown text={text} className="sheet-text" />
        </div>
      </div>
    </div>
  );
}

/**
 * Atlas's words above its questions (old Atlas leadFor): whole as a rule; only their first line
 * when they already carry every question, or the questions print twice; nothing when that line is
 * itself a question, as beside the options it is the question again in other words.
 */
export function leadFor(lead: string, questions: readonly CapsuleQuestion[]): string {
  const text = lead.trim();
  if (questions.length === 0) return text;
  let kept = text;
  if (questions.every((each) => text.includes(each.question))) {
    kept =
      text
        .split("\n")
        .map((each) => each.trim())
        .find(Boolean) ?? "";
    if (questions.some((each) => kept.includes(each.question))) return "";
  }
  const oneQuestion = kept.endsWith("?") && !/[.!?\n]\s/.test(kept.slice(0, -1));
  return oneQuestion ? "" : kept;
}

function QuestionsView({ lead, questions, line, closesAt, sheetWidest, sheetTallest }: Questions) {
  const [chosen, setChosen] = useState<(string | null)[]>(() => questions.map(() => null));
  const choose = (index: number, option: string) =>
    setChosen((now) => now.map((was, i) => (i === index ? option : was)));
  const answers = chosen.filter((each): each is string => each !== null);
  const shownLead = leadFor(lead, questions);
  // The time card in the questions' place, when the one question carries times (P48).
  const times = questions.length === 1 ? timeOptionsOf(questions[0]) : null;
  if (times)
    return (
      <SheetFrame kind="questions" widest={sheetWidest} tallest={sheetTallest}>
        <TimeCard lead={shownLead || (questions[0]?.question ?? "")} options={times} />
      </SheetFrame>
    );
  return (
    <SheetFrame kind="questions" widest={sheetWidest} tallest={sheetTallest}>
      <div className="sheet-body">
        {shownLead && <SheetMarkdown text={shownLead} className="sheet-lead" />}
        {line && <p className="sheet-line">{line}</p>}
        <div className="sheet-questions">
          {questions.map((question, index) => (
            <Question
              key={index}
              question={question}
              chosen={chosen[index] ?? null}
              onChoose={(option) => choose(index, option)}
            />
          ))}
        </div>
      </div>
      <div className="sheet-foot sheet-foot-card">
        <span className="sheet-keys">
          <CloseKey />
          <button
            type="button"
            className="sheet-act"
            data-main-key=""
            disabled={answers.length !== questions.length}
            onClick={() => window.atlas.capsule.act({ kind: "answers", answers })}
          >
            Answer
          </button>
        </span>
        <Invite then="and answer" />
      </div>
      {closesAt !== undefined && (
        <TimeLeft key={closesAt} endsAt={closesAt} waitMs={LAST_MS} hairline />
      )}
    </SheetFrame>
  );
}

function Question({
  question,
  chosen,
  onChoose,
}: {
  question: CapsuleQuestion;
  chosen: string | null;
  onChoose: (option: string) => void;
}) {
  return (
    <fieldset className="sheet-question">
      <legend>{question.question}</legend>
      <div className="sheet-chips" role="radiogroup" aria-label={question.question}>
        {question.options.map((option) => (
          <button
            key={option}
            type="button"
            className="sheet-chip"
            role="radio"
            aria-checked={chosen === option}
            onClick={() => onChoose(option)}
          >
            {option}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
