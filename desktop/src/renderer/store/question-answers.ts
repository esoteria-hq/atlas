// Pending question answers belong to the window, their exact task/question and connection;
// route changes keep their countdown, never a component's stale chat-send callback.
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
  questionId: string | null;
  words: string;
  fileIds: string[];
  answers?: readonly string[];
}
interface PendingAnswer {
  heard: Heard;
  engine: EngineClient;
  answer: QuestionAnswer;
  phase: "held" | "sending" | "said";
  disconnect: () => void;
}
export const $questionAnswers = atom<Readonly<Record<string, PendingAnswer>>>({});
const engines = new WeakMap<EngineClient, string>();
const refreshAnswer = new WeakMap<EngineClient, (session: string, task: string) => void>();

export function setQuestionAnswerRefresh(
  engine: EngineClient,
  refresh: ((session: string, task: string) => void) | null,
) {
  if (refresh) refreshAnswer.set(engine, refresh);
  else refreshAnswer.delete(engine);
}

export function refreshQuestionAnswer(engine: EngineClient, session: string, task: string) {
  refreshAnswer.get(engine)?.(session, task);
}

/** A fresh direction supersedes held answers in that session, including a pending preflight. */
export function cancelQuestionAnswers(engine: EngineClient, session: string) {
  for (const [target, pending] of Object.entries($questionAnswers.get())) {
    if (
      pending.engine === engine &&
      pending.answer.sessionId === session &&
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

export function holdQuestionAnswer(engine: EngineClient, heard: Heard, answer: QuestionAnswer) {
  if ($questionAnswers.get()[heard.target]) return;
  if (engine.state !== "open") {
    toast(NOT_TAKEN);
    return;
  }
  const disconnect = engine.onState((state) => {
    if (state === "open") return;
    const went = $questionAnswers.get()[heard.target]?.phase === "said";
    forgetQuestionAnswer(heard.target);
    if (!went) toast(NOT_TAKEN);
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
  hear(heard);
}

/** Claim once, then recheck the exact task/question before the engine's fenced answer method.
 * Refresh that task's questions and only its chat if still open; never use the mutable send target. */
export async function sendQuestionAnswer(target: string) {
  const pending = $questionAnswers.get()[target];
  if (!pending || pending.phase !== "held") return;
  const sending: PendingAnswer = { ...pending, phase: "sending" };
  $questionAnswers.set({ ...$questionAnswers.get(), [target]: sending });
  const { engine, answer } = sending;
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
      refreshQuestionAnswer(engine, answer.sessionId, answer.taskId);
    } else {
      forgetQuestionAnswer(target);
      toast(CHANGED);
    }
  } catch (error) {
    if (!stillMine()) return;
    forgetQuestionAnswer(target);
    toast(failureWords(error, NOT_TAKEN));
  }
}
