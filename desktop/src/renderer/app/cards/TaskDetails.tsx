// The work's recorded task state under an Atlas card, folded away, for developer mode only.
import type { ExecutionCard } from "../../../contract/generated";
import { DurableTaskPanel } from "../session/DurableTaskPanel";

export function TaskDetails({ work }: { work: ExecutionCard }) {
  if (window.atlas?.developer !== true) return null;
  return (
    <details className="text-meta text-ink-3">
      <summary className="w-fit cursor-pointer">Task details</summary>
      <div className="mt-2">
        <DurableTaskPanel
          sessionId={work.task.session_id}
          taskId={work.id}
          privateProgress={work.origin.kind !== "routine"}
        />
      </div>
    </details>
  );
}
