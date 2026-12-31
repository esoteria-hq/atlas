// The question a thing on Needs you waits on, as its tile and its card both say it.
import type { TaskView } from "../../../contract/generated";
import { useTaskQuestions } from "../../api/asked-cards";
import { liveTasks, waitsOnRep } from "../../api/executions";
import type { Need } from "../../api/needs";

export function askingTask(need: Need): TaskView | undefined {
  if (need.kind !== "answer" || need.from !== "work") return undefined;
  return liveTasks(need.work).find(
    (task) => waitsOnRep(task, need.work) && task.wait_reason === "answer",
  );
}

const NO_TASK = { id: "", session_id: "", optional_question_id: null, updated_at: 0 };

/** Read as its card reads it, so a new question takes the old one's place on both. */
export const useAskedOf = (task: TaskView | undefined) =>
  useTaskQuestions(task ?? NO_TASK, { enabled: !!task });

/** Its words; null for a need that asks nothing, or while it is read. */
export function useAskedWords(need: Need): string | null {
  const task = askingTask(need);
  const read = useAskedOf(task);
  return (task && read.data?.questions[0]?.question) || null;
}
