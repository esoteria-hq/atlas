// A task's waiting question card, shared between WorkAsks and DurableTaskPanel.
import { useState } from "react";
import type { ExecutionCard, TaskView } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { attempt } from "../../lib/attempt";
import { QuestionCard } from "./QuestionCard";
import type { Answer } from "./use-asking";

export function TaskQuestionCard({
  task,
  from,
  refresh,
  notNow,
  problem: attentionProblem,
}: {
  task: TaskView;
  from?: ExecutionCard;
  refresh: () => void;
  notNow?: {
    press: (question?: string | null) => void;
    dismiss: (question?: string | null) => void;
    stopBringing?: () => void;
    busy: boolean;
  };
  problem?: string | null;
}) {
  const engine = useEngine();
  const [problem, setProblem] = useState<string | null>(null);
  const answer: Answer = async ({ text, by, questionId, fileIds }) => {
    setProblem(null);
    const result = await attempt(
      engine
        .once("task.answer", {
          task_id: task.id,
          text,
          ...(questionId !== undefined ? { question_id: questionId } : {}),
          ...(by === "spoken" ? { by } : {}),
          ...(fileIds.length ? { file_ids: [...fileIds] } : {}),
        })
        .then(answerOf),
    );
    if (!result.ok) {
      setProblem(
        result.error instanceof Error ? result.error.message : "Your answer could not be saved.",
      );
      return false;
    }
    if (!result.value.accepted) {
      setProblem("The task changed. Refresh and try again.");
      return false;
    }
    refresh();
    return true;
  };
  return (
    <QuestionCard
      task={task}
      answer={answer}
      holdPress
      from={from}
      work={from}
      problem={problem ?? attentionProblem ?? null}
      notNow={notNow}
    />
  );
}
