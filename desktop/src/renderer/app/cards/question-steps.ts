// Question selection and submission, shared by click, letter key and voice.
import { useState } from "react";
import type { AskedQuestion, DecisionBy } from "../../../contract/generated";
import type { Sayable } from "../../components/say";
import type { QuestionReply } from "../../store/question-answers";
import { fold } from "../../store/say";

export const SKIPPED = "skipped";
export const ANSWER = "Answer";
export const DONE = "Done";
export const SOMETHING_ELSE = "Something else…";

export const writesOwn = (question: AskedQuestion, opened: boolean) =>
  question.options.length === 0 ||
  question.answer_kind === "file" ||
  (question.allow_custom !== false && opened);

/** The answer Atlas suggests to a question of its own work, and why, as the engine marks it; null
 * for a question that suggests none, or whose suggestion the user should read the card for. */
export function suggestionOf(question: AskedQuestion): { option: string; why: string } | null {
  if (question.presentation === "widget" || question.multi_select) return null;
  for (const option of question.options) {
    const details = question.option_details?.[option];
    if (details?.style === "primary" && details.description && option !== question.danger)
      return { option, why: details.description };
  }
  return null;
}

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
  answer: (reply: QuestionReply) => void;
  disabled: boolean;
  tapAnswers?: boolean;
}) {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<(string | undefined)[]>([]);
  const [picks, setPicks] = useState<string[][]>([]);
  const [drafts, setDrafts] = useState<string[]>([]);
  const [opened, setOpened] = useState<boolean[]>([]);
  const several = questions.length > 1;
  const last = step === questions.length - 1;
  const question = questions.at(step);
  const pendingAt = (index: number) => pendingOf(picks, drafts, index);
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
  const settleAt = ({ index, said, advanceOnLast = tapAnswers, by = "pressed" }: Settling) => {
    if (disabled) return;
    const settled = Object.assign([...answers], { [index]: said });
    setAnswers(settled);
    const lastOne = index === questions.length - 1;
    if (!several || (lastOne && advanceOnLast)) send({ settled, by });
    else setStep(lastOne ? index : index + 1);
  };
  const settle = (choice: Omit<Settling, "index">) => settleAt({ index: step, ...choice });
  const clearIfUnanswered = (index: number) => {
    setAnswers((current) =>
      current[index] !== undefined && current[index] !== SKIPPED
        ? Object.assign([...current], { [index]: undefined })
        : current,
    );
  };
  const pickAt = ({ index, option, by = "pressed" }: QuestionPick) => {
    if (disabled) return;
    if (questions[index]?.multi_select) {
      const nextPicks = toggled(picks[index] ?? [], option);
      setPicks((current) =>
        Object.assign([...current], { [index]: toggled(current[index] ?? [], option) }),
      );
      if (nextPicks.length === 0 && !(drafts[index] ?? "").trim()) clearIfUnanswered(index);
      return;
    }
    setDrafts((current) => Object.assign([...current], { [index]: "" }));
    settleAt({ index, said: option, by });
  };
  const pick = (option: string) => pickAt({ index: step, option });
  const clearedCurrent = () => {
    const q = questions[step];
    const shouldClear =
      answers[step] !== undefined &&
      answers[step] !== SKIPPED &&
      (!!q?.multi_select || q?.options.length === 0);
    if (!shouldClear) return answers;
    const settled = Object.assign([...answers], { [step]: undefined });
    setAnswers(settled);
    return settled;
  };
  const next = () => {
    if (disabled || last) return;
    const said = pendingAt(step);
    if (said) settle({ said });
    else {
      clearedCurrent();
      setStep(step + 1);
    }
  };
  const done = (by: DecisionBy = "pressed") => {
    if (disabled) return;
    const said = pendingAt(step);
    if (said) settle({ said, advanceOnLast: true, by });
    else if (several) send({ settled: clearedCurrent(), by });
  };
  return {
    step,
    back: () => setStep(Math.max(0, step - 1)),
    answers,
    picks,
    drafts,
    setDraft: (words: string) => {
      const hadDraft = (drafts[step] ?? "").trim() !== "";
      setDrafts((current) => Object.assign([...current], { [step]: words }));
      const keptOption =
        question !== undefined &&
        !question.multi_select &&
        answers[step] !== undefined &&
        question.options.includes(answers[step]);
      if (hadDraft && !words.trim() && (picks[step] ?? []).length === 0 && !keptOption)
        clearIfUnanswered(step);
    },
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
      setPicks((current) => Object.assign([...current], { [step]: [] }));
      setDrafts((current) => Object.assign([...current], { [step]: "" }));
      settle({ said: SKIPPED, advanceOnLast: true });
    },
    pending: !disabled && pendingAt(step) !== "",
    answered: questions.every((_, index) => answers[index] !== undefined),
    sendAll: (by: DecisionBy = "pressed") => send({ settled: answers, by }),
  };
}

const pendingOf = (picks: readonly string[][], drafts: readonly string[], index: number) =>
  [...(picks[index] ?? []), (drafts[index] ?? "").trim()].filter(Boolean).join("\n");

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
    if (settled[0] === undefined) return 0;
    answer({
      text: settled[0] === SKIPPED && only ? `${only.question}: ${SKIPPED}` : String(settled[0]),
      answers: [String(settled[0])],
      by,
    });
    return null;
  }
  const open = questions.findIndex((_, index) => settled[index] === undefined);
  if (open >= 0) return open;
  const each = questions.map((_, index) => String(settled[index]));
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

/** Question options as say phrases; words two questions both offer are no phrase. */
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

const SAID_BEFORE = [ANSWER, "Send"];

export const answerToSay = (send: (by: DecisionBy) => void): Sayable[] =>
  [DONE, ...SAID_BEFORE].map((words) => ({
    words,
    run: () => send("spoken"),
    effect: "goes",
    doing: "Telling Atlas your answers",
  }));

function typesHere(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target instanceof HTMLTextAreaElement) return true;
  if (target instanceof HTMLSelectElement) return true;
  return (
    target instanceof HTMLInputElement && !["button", "checkbox", "radio"].includes(target.type)
  );
}

interface LetterPress {
  key: string;
  target: EventTarget | null;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  defaultPrevented: boolean;
  repeat?: boolean;
  preventDefault: () => void;
}

/**
 * A question's letter key: A picks the first option; never while the user types or holds a
 * modifier.
 */
export function letterKey(
  event: LetterPress,
  question: AskedQuestion | undefined,
  pick: (option: string) => void,
  write?: () => void,
) {
  if (!question || event.defaultPrevented || typesHere(event.target)) return;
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

export const letterOf = (index: number) => String.fromCharCode("A".charCodeAt(0) + index);
