// Pending question answers belong to the window, so a route change keeps their countdown.
import { answerOf, failureWords } from "../api";
import { atom } from "nanostores";
import type { EngineClient } from "../api";
import type { DecisionBy } from "../../contract/generated";
import { toast } from "../components/toast";
import { hear, type Heard, undoHeard } from "./voice";

const NOT_TAKEN = "Atlas couldn't take your answer. Try again in a moment.";
const CHANGED = "That question changed before your answer went. Check it and answer again.";

export interface QuestionReply {
  text: string;
  by: DecisionBy;
  answers?: readonly string[];
}

export interface QuestionAnswer {
  taskId: string;
  sessionId: string;
  chatSessionId?: string | undefined;
  questionId: string | null;
  words: string;
  fileIds: string[];
  answers?: readonly string[];
}
interface PendingAnswer {
  heard: Heard;
  engine: EngineClient;
  answer: QuestionAnswer;
  /** `failed`: it didn't go, and `problem` says why; it stands until sent again or taken back. */
  phase: "held" | "sending" | "said" | "failed";
  problem?: string;
  disconnect: () => void;
}
export const $questionAnswers = atom<Readonly<Record<string, PendingAnswer>>>({});
const engines = new WeakMap<EngineClient, string>();
/** What a chat does with an answer to its question. */
interface Answering {
  /** It was taken: the chat and its task are read again. */
  refresh(session: string, task: string): void;
  /** It is on its way: the chat is at work at once. Returns the way back for one not taken. */
  goesOn(session: string): () => void;
}
const answering = new WeakMap<EngineClient, Answering>();

export function setAnswering(engine: EngineClient, chats: Answering | null) {
  if (chats) answering.set(engine, chats);
  else answering.delete(engine);
}

export function refreshQuestionAnswer(engine: EngineClient, session: string, task: string) {
  answering.get(engine)?.refresh(session, task);
}

/** An answer Atlas waited on is on its way to it. */
export const answerGoes = (engine: EngineClient, session: string): (() => void) =>
  answering.get(engine)?.goesOn(session) ?? (() => undefined);

/** A fresh direction supersedes held answers in that session, including a pending preflight. */
export function cancelQuestionAnswers(engine: EngineClient, session: string) {
  for (const [target, pending] of Object.entries($questionAnswers.get())) {
    if (
      pending.engine === engine &&
      (pending.answer.chatSessionId ?? pending.answer.sessionId) === session &&
      pending.phase !== "said"
    )
      forgetQuestionAnswer(target);
  }
}

export function questionTarget(engine: EngineClient, task: string, question: string | null) {
  if (!engines.has(engine)) engines.set(engine, crypto.randomUUID());
  return `question-${engines.get(engine)}-${task}-${question}`;
}

export function forgetQuestionAnswer(target: string) {
  $questionAnswers.get()[target]?.disconnect();
  undoHeard(target);
  $questionAnswers.set(
    Object.fromEntries(Object.entries($questionAnswers.get()).filter(([id]) => id !== target)),
  );
}

/** The answer in `session` still waiting out its Undo, so Escape can take it back. */
export const heldAnswerIn = (session: string | null): boolean =>
  Object.values($questionAnswers.get()).some(
    ({ phase, answer }) =>
      phase === "held" && (answer.chatSessionId ?? answer.sessionId) === session,
  );

const isDrawn = (task: string) =>
  document.querySelector(`[data-question-card="${CSS.escape(task)}"]`) !== null;

/** Keeps what the user answered on its card, with why it didn't go; said aloud when its card isn't
 * on screen. */
function failQuestionAnswer(target: string, problem: string) {
  const pending = $questionAnswers.get()[target];
  if (!pending) return;
  undoHeard(target);
  $questionAnswers.set({
    ...$questionAnswers.get(),
    [target]: { ...pending, phase: "failed", problem },
  });
  if (!isDrawn(pending.answer.taskId)) toast(problem);
}

/** Sends an answer that didn't go once more, as it was. */
export function sendAnswerAgain(target: string) {
  const pending = $questionAnswers.get()[target];
  if (pending?.phase !== "failed") return;
  const { problem: _, ...answer } = pending;
  $questionAnswers.set({ ...$questionAnswers.get(), [target]: { ...answer, phase: "held" } });
  void sendQuestionAnswer(target);
}

export function holdQuestionAnswer(engine: EngineClient, heard: Heard, answer: QuestionAnswer) {
  const before = $questionAnswers.get()[heard.target];
  if (before?.phase === "failed") forgetQuestionAnswer(heard.target);
  else if (before) return;
  if (engine.state !== "open") {
    toast(NOT_TAKEN);
    return;
  }
  const disconnect = engine.onState((state) => {
    if (state === "open") return;
    const phase = $questionAnswers.get()[heard.target]?.phase;
    if (phase === "said") forgetQuestionAnswer(heard.target);
    else if (phase !== "failed") failQuestionAnswer(heard.target, NOT_TAKEN);
  });
  $questionAnswers.set({
    ...$questionAnswers.get(),
    [heard.target]: {
      heard,
      engine,
      answer: {
        ...answer,
        fileIds: [...answer.fileIds],
        ...(answer.answers ? { answers: [...answer.answers] } : {}),
      },
      phase: "held",
      disconnect,
    },
  });
  hear(heard, () => forgetQuestionAnswer(heard.target));
}

/**
 * Claim once, then recheck the exact task and question before the engine's fenced answer method.
 */
export async function sendQuestionAnswer(target: string) {
  const pending = $questionAnswers.get()[target];
  if (!pending || pending.phase !== "held") return;
  const sending: PendingAnswer = { ...pending, phase: "sending" };
  $questionAnswers.set({ ...$questionAnswers.get(), [target]: sending });
  const { engine, answer } = sending;
  const session = answer.chatSessionId ?? answer.sessionId;
  let giveBack = () => {};
  const stillMine = () => engine.state === "open" && $questionAnswers.get()[target] === sending;
  try {
    const [listed, question] = await Promise.all([
      engine.request("task.list", { task_id: answer.taskId }),
      engine.request("task.questions", { task_id: answer.taskId }),
    ]);
    if (!stillMine()) return;
    const task = listed.tasks.find((task) => task.id === answer.taskId);
    if (
      !task ||
      task.session_id !== answer.sessionId ||
      (question.blocking !== false &&
        (task.status !== "waiting" || task.wait_reason !== "answer")) ||
      (question.blocking === false && task.optional_question_id !== answer.questionId) ||
      task.stop_requested ||
      task.superseded ||
      question.question_id !== answer.questionId ||
      !question.questions.length ||
      (question.set_aside_until ?? 0) > Date.now() / 1_000
    ) {
      forgetQuestionAnswer(target);
      toast(CHANGED);
      return;
    }
    if (question.blocking !== false) giveBack = answerGoes(engine, session);
    const { accepted } = await engine
      .once("task.answer", {
        task_id: answer.taskId,
        question_id: answer.questionId,
        text: answer.words,
        ...(!pending.heard.pressed ? { by: "spoken" as const } : {}),
        ...(answer.answers ? { answers: [...answer.answers] } : {}),
        ...(answer.fileIds.length ? { file_ids: answer.fileIds } : {}),
      })
      .then(answerOf);
    if (!stillMine()) return;
    if (accepted) {
      $questionAnswers.set({ ...$questionAnswers.get(), [target]: { ...sending, phase: "said" } });
      refreshQuestionAnswer(engine, session, answer.taskId);
    } else {
      giveBack();
      failQuestionAnswer(target, CHANGED);
    }
  } catch (error) {
    giveBack();
    if (stillMine()) failQuestionAnswer(target, failureWords(error, NOT_TAKEN));
  }
}
