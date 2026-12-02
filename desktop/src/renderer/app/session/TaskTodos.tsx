// Read-only paginated checklist claims alongside an existing durable Task.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { TaskTodoPageView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Button } from "../../components/ui/button";

const LABELS = {
  pending: "Pending",
  in_progress: "In progress",
  blocked: "Blocked",
  completed: "Completed",
  cancelled: "Cancelled",
};

export function TaskTodos({ taskId, preview }: { taskId: string; preview: TaskTodoPageView }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [offset, setOffset] = useState(0);
  const read = useQuery({
    queryKey: ["task-todos", taskId, preview.revision, offset],
    enabled: expanded,
    queryFn: async () => {
      const result = await engine.request("task.todos", { task_id: taskId, offset, limit: 50 });
      if (result.revision !== preview.revision) {
        await queries.invalidateQueries({ queryKey: ["durable-tasks"] });
      }
      return result;
    },
    refetchInterval: (query) => (query.state.status === "error" ? false : 1000),
  });
  const page = expanded ? read.data : preview;
  const counts = page?.counts ?? preview.counts;
  const completed = counts.completed ?? 0;
  const cancelled = counts.cancelled ?? 0;
  const total = page?.total ?? preview.total;
  return (
    <section aria-label="To-do list" className="my-3 flex flex-col gap-2">
      <h3 className="font-medium">To-do list</h3>
      <p>
        {completed} completed, {total - completed - cancelled} remaining, {cancelled} cancelled
      </p>
      {expanded && read.isPending && <p role="status">Reading to-do items</p>}
      {expanded && read.isError ? (
        <div>
          <p role="status">To-do items could not be read.</p>
          <Button size="sm" variant="ghost" onClick={() => void read.refetch()}>
            Try again
          </Button>
        </div>
      ) : (
        <ol aria-label="To-do items" start={offset + 1}>
          {page?.items.map((item) => (
            <li key={item.id} className="mb-1">
              <span>{item.text}</span>
              {" : "}
              <span>{LABELS[item.status]}</span>
              {item.note && <p className="whitespace-pre-wrap text-ink-3">{item.note}</p>}
            </li>
          ))}
        </ol>
      )}
      {!expanded && preview.next_offset != null && (
        <Button size="sm" variant="ghost" onClick={() => setExpanded(true)}>
          Show full to-do list
        </Button>
      )}
      {expanded && page && !read.isError && (
        <div className="flex gap-2">
          {offset > 0 && (
            <Button size="sm" variant="ghost" onClick={() => setOffset(Math.max(0, offset - 50))}>
              Previous items
            </Button>
          )}
          {page.next_offset != null && (
            <Button size="sm" variant="ghost" onClick={() => setOffset(page.next_offset ?? 0)}>
              Next items
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
