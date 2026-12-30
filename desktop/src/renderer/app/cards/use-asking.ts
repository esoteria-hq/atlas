// One question card's state: what is asked, the answer held or sent, and the keys that give it.
import { useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { type RefObject, useRef, useState } from "react";
import { answerOf, failureWords } from "../../api";
import type { AskedQuestion, TaskQuestionsResult, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS } from "../../api/executions";
import { attempt } from "../../lib/attempt";
import { dismissedNow } from "../session/use-tasks";
import { useQuestionKeys } from "../../components/use-question-keys";
import { useArrivesWhole } from "../../lib/use-arrives-whole";
import { useSettles } from "../../lib/use-settles";
import type { CardFrom } from "../../components/card-frame";
import { useSaid } from "../../components/say";
import type { WorkWorth } from "../approvals/CategoryTag";
import { setAside } from "../../../shared/card-outcome";
import { useLitCard } from "../../store/lit-card";
import { useStore } from "@nanostores/react";
import { useKeysWait } from "../../store/reach";
import { optionsToSay, useHeldAnswer, useQuestionTakesWords } from "../session/held-answer";
import {
  $questionAnswers,
  questionTarget,
  type QuestionReply,
  sendQuestionAnswer,
} from "../../store/question-answers";
import { pressUndoMs, UNDO_MS, undoHeard } from "../../store/voice";
import { useBoxHandles } from "../session/box-handle";
import type { Going } from "./AnswerTray";
import { useQuestionFiles } from "./QuestionFiles";
import {
  answerOfKey,
  answerToSay,
  choicesToSay,
  isTyped,
  letterKey,
  type Progress,
  startsWords,
  useSteps,
  writesOwn,
} from "./question-steps";

type AnswerInput = Required<QuestionReply> & {
  questionId: TaskQuestionsResult["question_id"];
  fileIds: readonly string[];
};

/** True once the exact question's answer and attached file IDs were accepted. */
export type Answer = (input: AnswerInput) => Promise<boolean>;

export interface AnsweredQuestions {
  questions: readonly AskedQuestion[];
  answers: readonly string[];
}

export interface JustAnswered extends AnsweredQuestions {
  question_id: string;
  /** Where a held answer is sent from (`$questionAnswers`); none for one sent at once. */
  target?: string;
}

/** The same letter within this is one press made twice, not the next answer. */
const TWICE_MS = 400;
/** Letters pressed one soon after another, which may be a sentence and no answer's own key. */
interface Typed {
  readonly words: string;
  readonly at: number;
  /** How the questions stood before the first of them. */
  readonly from: Progress | null;
}
const NOTHING_TYPED: Typed = { words: "", at: Number.NEGATIVE_INFINITY, from: null };
export const SAME_SENTENCE_MS = 700;
/** Shorter after the letter that opens the user's own words, which is meant as a key. */
const SAME_WORD_MS = 300;
/** Longer in the message box, where a letter is more often a message's first. */
const SAME_MESSAGE_MS = 1_200;

const NONE_ASKED: readonly AskedQuestion[] = [];

const DISMISS_FAILED = "Atlas couldn't dismiss this question. Try again in a moment.";

export interface QuestionCardProps {
  task: TaskView;
  chatSessionId?: string | null | undefined;
  answer: Answer;
  /** The answer has gone: what was asked and said, for the line it settles to. */
  onAnswered?: ((given: JustAnswered) => void) | undefined;
  canSend?: boolean | undefined;
  takesWords?: boolean | undefined;
  holdPress?: boolean | undefined;
  from?: CardFrom | null | undefined;
  work?: WorkWorth | null | undefined;
  meta?: string | undefined;
  problem?: string | null | undefined;
  notNow?:
    | {
        press: (question?: string | null) => void;
        dismiss: (question?: string | null) => void;
        busy: boolean;
        backNow?: (question?: string | null) => void;
        stopBringing?: () => void;
      }
    | undefined;
  settled?: boolean | undefined;
  inChat?: boolean | undefined;
}

export type AskedProps = QuestionCardProps & { asked: UseQueryResult<TaskQuestionsResult> };

export function useAsking(
  {
    task,
    chatSessionId,
    asked,
    answer,
    onAnswered,
    canSend = true,
    takesWords = false,
    holdPress = false,
    notNow,
    settled = false,
    inChat = false,
  }: AskedProps,
  {
    card,
    ownWords,
  }: { card: RefObject<HTMLDivElement | null>; ownWords: RefObject<HTMLInputElement | null> },
) {
  const engine = useEngine();
  const boxes = useBoxHandles();
  const queries = useQueryClient();
  const questions = asked.data?.questions ?? NONE_ASKED;
  const quiet =
    settled ||
    setAside({
      lifecycle: { status: "pending", set_aside_until: asked.data?.set_aside_until ?? null },
    });
  const questionId = asked.data?.question_id;
  const chatSession = chatSessionId ?? task.session_id;
  const files = useQuestionFiles(task, asked, inChat);
  const litCard = useLitCard();
  const [sending, setSending] = useState(false);
  const [dismissing, setDismissing] = useState(false);
  const [dismissProblem, setDismissProblem] = useState<string | null>(null);
  const send = async ({ text, by, answers = [] }: QuestionReply) => {
    setSending(true);
    setDismissProblem(null);
    const went = await answer({ text, by, questionId, fileIds: [...files.ids], answers });
    setSending(false);
    if (went) {
      if (questionId) onAnswered?.({ questions, answers, question_id: questionId });
      void asked.refetch();
    }
    return went;
  };
  const voice = useHeldAnswer({
    taskId: task.id,
    sessionId: task.session_id,
    ...(chatSessionId ? { chatSessionId } : {}),
    questionId: questionId ?? null,
    fileIds: files.ids,
  });
  const outOfReach = useKeysWait();
  const disabled =
    sending || dismissing || !!notNow?.busy || files.busy || !canSend || quiet || outOfReach;
  const dismissInChat =
    inChat && !notNow && questionId && !task.optional_question_id && asked.data?.blocking !== false
      ? () => {
          if (disabled) return;
          setDismissing(true);
          setDismissProblem(null);
          void attempt(
            engine
              .once("task.dismiss_question", {
                task_id: task.id,
                question_id: questionId,
              })
              .then(answerOf),
          )
            .then(async (done) => {
              if (!done.ok) {
                setDismissProblem(failureWords(done.error, DISMISS_FAILED));
                return;
              }
              if (!done.value.accepted) {
                setDismissProblem(DISMISS_FAILED);
                return;
              }
              await dismissedNow(queries, chatSession, task.id);
              void queries.invalidateQueries({ queryKey: EXECUTIONS });
            })
            .finally(() => setDismissing(false));
        }
      : undefined;
  const go = (reply: QuestionReply) => {
    if (!holdPress) return void send(reply);
    const { answers, ...base } = reply;
    hold(reply.by === "spoken" && answers !== undefined ? { ...base, answers } : base);
  };
  const steps = useSteps({ questions, answer: go, disabled, tapAnswers: holdPress });
  const target = questionTarget(engine, task.id, questionId ?? null);
  const pending = useStore($questionAnswers)[target];
  const heard = pending && pending.phase !== "said" ? pending.heard : null;
  const hold = (reply: QuestionReply) => {
    if (questionId && !steps.several)
      onAnswered?.({ questions, answers: [reply.text], question_id: questionId, target });
    voice.hold(reply);
  };
  const going: Going | null = heard && {
    words: heard.words,
    at: heard.at,
    wait: pending?.phase !== "held" ? 0 : heard.pressed ? pressUndoMs() : UNDO_MS,
  };
  const gone = pending?.phase === "said" ? pending.heard.words : null;
  useSettles(card, {
    id: task.id,
    open: !gone && !settled,
    leaving: sending || pending?.phase === "sending",
  });
  useArrivesWhole(card, !holdPress && !settled && !!steps.question);
  const only = steps.several ? undefined : questions[0];
  useQuestionTakesWords({
    takes: takesWords && !!only && !voice.taken && !disabled,
    hold,
  });
  const listening = !voice.taken && !disabled;
  const lit = takesWords && (listening || !!going) && !!only && litCard === null;
  const write = () => ownWords.current?.focus();
  // One press answers, and is held so it can be changed before it goes.
  const pick = (option: string) => {
    if (disabled) return;
    if (steps.several || only?.multi_select) return steps.pick(option);
    if (voice.taken && !voice.held) return;
    if (voice.held?.words === option) return;
    // The keyboard goes with the pick, so its ring is never left on another answer.
    const cell = (at: string) =>
      card.current?.querySelector<HTMLElement>(`button[data-answer]${at}`) ?? null;
    if (cell(":focus")) cell(`[data-answer="${only?.options.indexOf(option)}"]`)?.focus();
    voice.undo();
    hold({ text: option, by: "pressed", ...(!holdPress && { answers: [option] }) });
  };
  // The keys of the wait go with it, so what holds the keyboard is the answer taken back.
  const takeBack = () => {
    const picked = card.current?.querySelector<HTMLElement>("button[data-picked]");
    const onItsKeys = document.activeElement?.closest("[data-going-foot]");
    voice.undo();
    if (onItsKeys) picked?.focus();
  };
  const sendNow = () => {
    if (!voice.held) return;
    undoHeard(target);
    void sendQuestionAnswer(target);
  };
  const typed = useRef<Typed>(NOTHING_TYPED);
  /** What the keys pressed just before this one spell, if it goes on with them. */
  const spelled = (event: KeyboardEvent, within: number): Typed =>
    event.timeStamp - typed.current.at < within ? typed.current : NOTHING_TYPED;
  /** The letter that answered the question before, pressed again in a hurry: for that one still. */
  const twice = (event: KeyboardEvent): boolean => {
    const { words, at, from } = typed.current;
    const again = words.at(-1) === event.key && event.timeStamp - at < TWICE_MS;
    return again && !!from && from.step !== steps.step;
  };
  const onKey = (event: KeyboardEvent, words: boolean) => {
    if (!isTyped(event)) return;
    if (twice(event)) {
      event.preventDefault();
      return;
    }
    const was = spelled(event, SAME_SENTENCE_MS);
    const goesOn = was.words !== "";
    const from = was.from ?? steps.progress;
    typed.current = { words: was.words + event.key, at: event.timeStamp, from };
    letterKey(event, steps.question, pick, goesOn ? undefined : write);
    const asked = questions[from.step];
    if (event.defaultPrevented || !words || !asked || !writesOwn(asked)) return;
    const onKeyItself = event.target instanceof Element && event.target.closest("button, a");
    if (event.key === " " && onKeyItself) return;
    if (!goesOn && !startsWords(event.key)) return;
    if (going) voice.undo();
    // "Ask" begins with A: the letters so far were a sentence's, so the answers they gave go.
    if (goesOn) {
      event.preventDefault();
      steps.returnTo(from, typed.current.words);
    }
    write();
  };
  /** Its own letter opened the user's words: what is typed next goes on from that letter. */
  const onFirst = (event: KeyboardEvent) => {
    const { words } = spelled(event, SAME_WORD_MS);
    typed.current = NOTHING_TYPED;
    if (words === "" || event.key.length !== 1) return;
    // "c" then "From" is a key and a sentence; "Can" and "can" are words.
    if (words === words.toLowerCase() && event.key !== event.key.toLowerCase()) return;
    if (event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
    event.preventDefault();
    steps.setDraft(words + event.key);
  };
  const onBoxKey = (event: KeyboardEvent): boolean => {
    const was = spelled(event, SAME_MESSAGE_MS);
    if (event.key === "Enter" && !event.shiftKey && voice.held) {
      sendNow();
      return true;
    }
    if (event.repeat) return was.words !== "";
    if (twice(event)) return true;
    if (event.key.length !== 1 || !steps.question) return false;
    if (was.words !== "" && was.from) {
      if (going) voice.undo();
      steps.returnTo(was.from);
      typed.current = NOTHING_TYPED;
      return !!boxes?.put(was.words + event.key);
    }
    const option = answerOfKey(event.key, steps.question);
    if (option === undefined) return false;
    typed.current = { words: event.key, at: event.timeStamp, from: steps.progress };
    pick(option);
    return true;
  };
  const answersHere = (listening || (!!voice.held && !disabled)) && !!steps.question;
  // One question waiting, so a letter in the empty message box can only be meant for it.
  const inBox = !!boxes && takesWords && litCard === null;
  useQuestionKeys(card, {
    live: answersHere,
    lit: lit ? "anywhere" : "card",
    onKey,
    onBoxKey: inBox && answersHere ? onBoxKey : null,
    onTakeBack: voice.held || voice.problem ? takeBack : null,
    leaves:
      sending ||
      dismissing ||
      (!holdPress && !!notNow?.busy) ||
      pending?.phase === "sending" ||
      pending?.phase === "said",
    onLeave: () =>
      boxes ? boxes.focus() : document.querySelector("main")?.focus({ preventScroll: true }),
  });
  const waitingSaid = useSaid(
    !listening
      ? []
      : steps.several
        ? [
            ...choicesToSay({ questions, pickAt: steps.pickAt }),
            ...(steps.answered ? answerToSay(steps.sendAll) : []),
          ]
        : only?.multi_select
          ? [
              ...choicesToSay({ questions, pickAt: steps.pickAt }),
              ...(steps.pending ? answerToSay(steps.done) : []),
            ]
          : optionsToSay({
              options: only?.options ?? [],
              click: (option) => steps.settle({ said: option }),
              hold,
            }),
  );
  return {
    questions,
    quiet,
    questionId,
    files,
    voice,
    disabled,
    dismissInChat,
    dismissProblem,
    go,
    steps,
    going,
    gone,
    pick,
    sendNow,
    /** The keyboard rests in the chat's message box, which keeps the letter after the answers. */
    inChatBox: !!boxes,
    /** Letters go to the message box until the card is entered. */
    onFirst,
    keyless: !!boxes && !inBox,
    /** Its letters are heard only while the keyboard is on its card, and look it. */
    keysOnCard: !boxes && !lit,
    takeBack,
    lit,
    waitingSaid,
  };
}
