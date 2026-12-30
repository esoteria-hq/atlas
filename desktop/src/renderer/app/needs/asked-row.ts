// The question a row of Needs you waits on, and the suggested answer the row can give in one press.
import type { Need } from "../../api/needs";
import { suggestionOf } from "../cards/question-steps";
import { useHeldAnswer } from "../session/held-answer";
import { askingTask, useAskedOf } from "./asked-question";

export interface AskedRow {
  /** The question's words; null for a need that asks none, or while it is read. */
  question: string | null;
  /** What Atlas suggests, when the need is one question it has an answer to suggest for. */
  suggestion: { option: string; why: string } | null;
  held: ReturnType<typeof useHeldAnswer>;
  taskId: string;
  questionId: string | null;
}

/** The row reads the question as its card does, so a new one takes the old one's place on both. */
export function useAskedRow(need: Need): AskedRow {
  const task = askingTask(need);
  const read = useAskedOf(task);
  const asked = task ? read.data : undefined;
  const [first, ...others] = asked?.questions ?? [];
  const questionId = asked?.question_id ?? null;
  const held = useHeldAnswer({
    taskId: task?.id ?? "",
    sessionId: task?.session_id ?? "",
    questionId,
    fileIds: [],
  });
  return {
    question: first?.question ?? null,
    suggestion: first && questionId && !others.length ? suggestionOf(first) : null,
    held,
    taskId: task?.id ?? "",
    questionId,
  };
}
