// Which routine runs left something waiting for the user on Needs you, read from the list Needs you
// draws.
import { useStore } from "@nanostores/react";
import { useExecutionCards } from "../../api/executions";
import { needsOf } from "../../api/needs";
import { useToday } from "../../lib/use-now";
import { stuckParts, useApprovals, waitingParts } from "../../store/approvals";
import type { RunReview } from "./RoutineSheets";

export function useRunReviews(): (taskId: string) => RunReview | undefined {
  const state = useStore(useApprovals().$approvals);
  const works = useExecutionCards().data?.cards ?? [];
  const today = useToday();
  const waiting = new Map<string, RunReview>();
  for (const need of needsOf({
    waiting: waitingParts(state),
    stuck: stuckParts(state),
    works,
    now: today,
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
