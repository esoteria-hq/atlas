// The sheet above the capsule: Compose's answer, the card it drafted to decide, and its questions.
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

const ANSWER_LEAST_PX = 336;
const MORE_PX = 8;
const LAST_MS = 5_000;

export function Sheet({ view }: { view: Shown }) {
  switch (view.kind) {
    case "meeting-offer":
      return <MeetingOffer view={view} />;
    case "answer":
      return <AnswerView key={view.text} {...view} />;
    case "questions":
      return <QuestionsView key={JSON.stringify(view.questions)} {...view} />;
    case "review":
      return <ReviewView {...view} />;
    case "listening":
      return <>{view.under && <Held text={view.under} tallest={view.sheetTallest} />}</>;
    case "working":
    case "done":
    case "meeting-check-in":
    case "notice":
      return null;
  }
}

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
  settled?: boolean;
  litFor?: string;
  sheet?: RefObject<HTMLDivElement | null>;
  measured?: string;
  mirror?: RefObject<HTMLSpanElement | null>;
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
  const whole = shown === text;
  useEffect(() => {
    if (!whole) return;
    return nextFrame(() => window.atlas.capsule.act({ kind: "painted", view: "answer" }));
  }, [whole]);
  const { sheet, mirror } = useSheetWidth(text, ANSWER_LEAST_PX, sheetWidest);
  const copy = useCopyTick();
  const body = useRef<HTMLDivElement>(null);
  const [overflows, setOverflows] = useState(false);
  const [more, setMore] = useState(false);
  const measure = () => {
    const element = body.current;
    if (!element) return;
    const over = element.scrollHeight > element.clientHeight + 1;
    setOverflows(over);
    setMore(
      element.scrollHeight - element.clientHeight > MORE_PX &&
        element.scrollTop + element.clientHeight < element.scrollHeight - 1,
    );
  };
  useLayoutEffect(measure, [shown]);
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
  const waiting = card?.waiting && card.asked ? card : null;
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
              <button
                type="button"
                className="sheet-puts"
                onClick={() => window.atlas.capsule.act({ kind: "insert" })}
              >
                <span>{app ? `Insert in ${app}` : "Insert"}</span>
                <Caps caps={["Tab"]} />
              </button>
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
            {openable && !overflows && !bigger && <DoorKey />}
            {text && <CopyKey ticking={copy.ticking} onCopied={copy.tick} />}
            <CloseKey />
          </span>
        </div>
      )}
      {closesAt !== undefined && !card?.confirm && (
        <TimeLeft key={closesAt} endsAt={closesAt} waitMs={LAST_MS} hairline />
      )}
    </SheetFrame>
  );
}

export function cardInviteWords(card: CapsuleCard): string | null {
  if (!card.asked) return null;
  return card.clickOnly ? "and say “Not now”" : `and say “${card.yes}”`;
}

function DraftedCard({ card }: { card: CapsuleCard }) {
  const decide = (decision: "approve" | "not_now") =>
    window.atlas.capsule.act({ kind: "decide", card: card.id, decision });
  const sayable = !card.clickOnly && card.asked;
  const lit = card.waiting && card.asked;
  const invite = cardInviteWords(card);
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
