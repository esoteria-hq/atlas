// Question selection and submission, shared by click, letter key and voice: one pick answers a
// single-choice question, a multi-select question's picks wait for Done, and "Something else…"
// opens the user's own words. Several questions step with Back, Skip and Next, keeping each answer
// while moving between them, and Done on the last sends them all.
import { useState } from "react";
import type { AskedQuestion, DecisionBy } from "../../../contract/generated";
import type { Sayable } from "../../components/say";
import type { QuestionReply } from "../../store/question-answers";
import { fold } from "../../store/say";

/** A question the user skipped, as its answer says it. */
export const SKIPPED = "skipped";
/** The key that sends the user's own words. "Answer", never "Send", which is a message card's
 * yes. */
export const ANSWER = "Answer";
/** The key that sends a multi-select question's picks, or several questions' answers. */
export const DONE = "Done";
/** The last row of a question with options: it opens the user's own words. */
export const SOMETHING_ELSE = "Something else…";

/** Where the user writes their own answer: a question with no options or answered with a file
 * always shows it; one with options once "Something else…" opens it. */
export const writesOwn = (question: AskedQuestion, opened: boolean) =>
  question.options.length === 0 ||
  question.answer_kind === "file" ||
  (question.allow_custom !== false && opened);

interface QuestionPick {
  index: number;
  option: string;
  by?: DecisionBy;
}

interface Settling {
  index: number;
  said: string;
  advanceOnLast?: boolean;
  by?: DecisionBy;
}

export function useSteps({
  questions,
  answer,
  disabled,
  tapAnswers = false,
}: {
  questions: readonly AskedQuestion[];
  /** Sends the answer's words, and each question's answer for the card that stays once it went. */
  answer: (reply: QuestionReply) => void;
  disabled: boolean;
  /** A pick on the last question answers them all at once, as a single question's pick does: a
   * card whose answer waits out the click's Undo (Akash 2026-10-19, ESO-101 C4: one tap answers,
   * with the 5-second Undo). Inside a chat, with no Undo, the last one waits for Done. */
  tapAnswers?: boolean;
}) {
  const [step, setStep] = useState(0);
  // Each question's answer: an option, the user's words or picks, SKIPPED, or undefined while open.
  const [answers, setAnswers] = useState<(string | undefined)[]>([]);
  // A multi-select question's picks, not yet answered with.
  const [picks, setPicks] = useState<string[][]>([]);
  // What the user has written for each question and not yet answered with.
  const [drafts, setDrafts] = useState<string[]>([]);
  // The questions whose "Something else…" the user opened.
  const [opened, setOpened] = useState<boolean[]>([]);
  const several = questions.length > 1;
  const last = step === questions.length - 1;
  // Undefined while the questions haven't been read: the card shows none.
  const question = questions.at(step);
  const pendingAt = (index: number) =>
    pendingOf(picks, drafts, index) ||
    (!several && questions[index]?.presentation === "question" ? (answers[index] ?? "") : "");
  const send = ({
    settled,
    by = "pressed",
  }: {
    settled: readonly (string | undefined)[];
    by?: DecisionBy;
  }) => {
    const open = sendSettled({ questions, settled, by, answer });
    if (open !== null) setStep(open);
  };
  // Settle a question (the one showing, unless one was said), then send if it was the only or the
  // last one, or show the next.
  const settleAt = ({ index, said, advanceOnLast = tapAnswers, by = "pressed" }: Settling) => {
    if (disabled) return;
    const settled = Object.assign([...answers], { [index]: said });
    setAnswers(settled);
    const lastOne = index === questions.length - 1;
    if (!several || (lastOne && advanceOnLast)) send({ settled, by });
    else setStep(lastOne ? index : index + 1);
  };
  const settle = (choice: Omit<Settling, "index">) => settleAt({ index: step, ...choice });
  // A click, letter key or said option: a multi-select question's toggles; any other's answers it.
  const pickAt = ({ index, option, by = "pressed" }: QuestionPick) => {
    if (disabled) return;
    if (questions[index]?.multi_select) {
      setPicks((current) =>
        Object.assign([...current], { [index]: toggled(current[index] ?? [], option) }),
      );
      return;
    }
    setDrafts((current) => Object.assign([...current], { [index]: "" }));
    if (!several && questions[index]?.presentation === "question") {
      setAnswers([option]);
      return;
    }
    settleAt({ index, said: option, by });
  };
  const pick = (option: string) => pickAt({ index: step, option });
  /** Next: the question's words or picks answer it, and the next one shows, answered or not. */
  const next = () => {
    if (disabled || last) return;
    const said = pendingAt(step);
    if (said) settle({ said });
    else setStep(step + 1);
  };
  /** Done (or Answer): the question's words or picks answer it, and with several questions all of
   * them go, once each has an answer (else the first open one shows). Nothing to answer with on a
   * single question does nothing. */
  const done = (by: DecisionBy = "pressed") => {
    if (disabled) return;
    const said = pendingAt(step);
    if (said) settle({ said, advanceOnLast: true, by });
    else if (several) send({ settled: answers, by });
  };
  return {
    step,
    back: () => setStep(Math.max(0, step - 1)),
    answers,
    picks,
    drafts,
    setDraft: (words: string) => setDrafts(Object.assign([...drafts], { [step]: words })),
    /** Opens the user's own words on the question showing. */
    write: () => setOpened(Object.assign([...opened], { [step]: true })),
    writing: !!question && writesOwn(question, !!opened[step]),
    several,
    last,
    question,
    draft: (drafts[step] ?? "").trim(),
    settle,
    pick,
    pickAt,
    next,
    done,
    skip: () => {
      setDrafts(Object.assign([...drafts], { [step]: "" }));
      settle({ said: SKIPPED, advanceOnLast: true });
    },
    /** The question showing has words or picks to answer with. */
    pending: !disabled && pendingAt(step) !== "",
    /** Every question has its answer, from a pick or a skip. */
    answered: questions.every((_, index) => answers[index] !== undefined),
    sendAll: (by: DecisionBy = "pressed") => send({ settled: answers, by }),
  };
}

/** What Next or Done answers question `index` with: its picks and the user's words, one per line;
 * empty while there are none. */
const pendingOf = (picks: readonly string[][], drafts: readonly string[], index: number) =>
  [...(picks[index] ?? []), (drafts[index] ?? "").trim()].filter(Boolean).join("\n");

/** Sends the `settled` answers: a single question's (a skip naming its question), else every
 * question's once each has one. The step of the first still open, when one is. */
function sendSettled({
  questions,
  settled,
  by,
  answer,
}: {
  questions: readonly AskedQuestion[];
  settled: readonly (string | undefined)[];
  by: DecisionBy;
  answer: (reply: QuestionReply) => void;
}): number | null {
  const [only] = questions;
  if (questions.length <= 1) {
    answer({
      text: settled[0] === SKIPPED && only ? `${only.question}: ${SKIPPED}` : String(settled[0]),
      answers: [String(settled[0])],
      by,
    });
    return null;
  }
  const open = settled.findIndex((said) => said === undefined);
  if (open >= 0) return open;
  const each = settled.map(String);
  answer({
    text: questions.map((q, index) => `${q.question}: ${each[index]}`).join("\n"),
    answers: each,
    by,
  });
  return null;
}

function toggled(picks: readonly string[], option: string): string[] {
  return picks.includes(option) ? picks.filter((one) => one !== option) : [...picks, option];
}

/** Question options as say phrases, each selecting as a click does. Words
 * two questions both offer ("Not sure") are no phrase: said, they can't tell which. */
export function choicesToSay({
  questions,
  pickAt,
}: {
  questions: readonly AskedQuestion[];
  pickAt: (choice: QuestionPick) => void;
}): Sayable[] {
  const offered = questions.flatMap((question) => question.options.map(fold));
  const once = (option: string) => offered.filter((words) => words === fold(option)).length === 1;
  return questions.flatMap((question, index) =>
    question.options.filter(once).map((option) => ({
      words: option,
      run: () => pickAt({ index, option, by: "spoken" }),
      effect: "goes" as const,
      doing: `Choosing “${option}”`,
    })),
  );
}

/** Said before the key was Done, and still heard as it. */
const SAID_BEFORE = [ANSWER, "Send"];

/** The Done key's words, said once there is an answer to send, and "answer" and "send", which the
 * key said before: each goes at once, as its click does. */
export const answerToSay = (send: (by: DecisionBy) => void): Sayable[] =>
  [DONE, ...SAID_BEFORE].map((words) => ({
    words,
    run: () => send("spoken"),
    effect: "goes",
    doing: "Telling Atlas your answers",
  }));

/** The keys that type, which a letter never picks from. */
function typesHere(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target instanceof HTMLTextAreaElement) return true;
  if (target instanceof HTMLSelectElement) return true;
  return (
    target instanceof HTMLInputElement && !["button", "checkbox", "radio"].includes(target.type)
  );
}

/** A key pressed while a question card is focused or lit. */
interface LetterPress {
  key: string;
  target: EventTarget | null;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  defaultPrevented: boolean;
  /** A held key's repeat: it picks nothing (F4; a key that acts takes only a fresh press). */
  repeat?: boolean;
  preventDefault: () => void;
}

/** A question's letter key: A picks its first option, B the second, and the letter after the last
 * option opens "Something else…" (`write`). Never while the user types in a field (the chat's
 * box, the card's own answer) or holds a modifier, so it takes no typing and no shortcut. */
export function letterKey(
  event: LetterPress,
  question: AskedQuestion | undefined,
  pick: (option: string) => void,
  write?: () => void,
) {
  if (!question || event.defaultPrevented || typesHere(event.target)) return;
  // F4: a held letter answers once, on its fresh press; its repeats would answer the next
  // questions too.
  if (event.repeat) return;
  if (
    event.metaKey ||
    event.ctrlKey ||
    event.altKey ||
    !(
      /^[a-z]$/i.test(event.key) ||
      (question.presentation === "widget" && /^[1-9]$/.test(event.key))
    )
  )
    return;
  const index = /^[1-9]$/.test(event.key)
    ? Number(event.key) - 1
    : event.key.toLowerCase().charCodeAt(0) - "a".charCodeAt(0);
  const option = question.options[index];
  if (option !== undefined) pick(option);
  else if (
    write &&
    question.allow_custom !== false &&
    index === question.options.length &&
    question.options.length > 0
  )
    write();
  else return;
  event.preventDefault();
}

/** The letter that names option `index`: A, B, C… */
export const letterOf = (index: number) => String.fromCharCode("A".charCodeAt(0) + index);
