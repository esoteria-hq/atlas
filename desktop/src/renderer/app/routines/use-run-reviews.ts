// Which routine runs left something waiting for the user on Needs you (a held draft, a question, a
// fix only they can make), and where each one's Review opens it: read from the same list Needs you
// draws (`needsOf`), so a run's Review and Needs you always agree.
import { useStore } from "@nanostores/react";
import { useExecutionCards } from "../../api/executions";
import { needsOf } from "../../api/needs";
import { stuckParts, useApprovals, waitingParts } from "../../store/approvals";
import type { RunReview } from "./RoutineSheets";

/** Where Review opens a run's waiting card, by the run's task id; undefined for a run that left
 * nothing waiting for the user. */
export function useRunReviews(): (taskId: string) => RunReview | undefined {
  const state = useStore(useApprovals().$approvals);
  const works = useExecutionCards().data?.cards ?? [];
  const waiting = new Map<string, RunReview>();
  for (const need of needsOf({
    waiting: waitingParts(state),
    stuck: stuckParts(state),
    works,
  })) {
    if (need.from === "work") {
      if (!waiting.has(need.work.id)) waiting.set(need.work.id, { id: need.work.id });
    } else if (need.from === "approval" && need.part.card.execution_id) {
      const run = need.part.card.execution_id;
      if (!waiting.has(run)) waiting.set(run, { id: run, tab: need.part.card.id });
    }
  }
  return (taskId) => waiting.get(taskId);
}
