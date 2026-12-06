// The work behind Atlas cards, as the engine lists it (`execution.list`), for full-window tests:
// a routine's run or Atlas's own work with its task, seeded into the fake engine.
import type { ArtifactView, ExecutionCard, TaskView } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

/** Seeds one piece of work, made now unless `card` says when: its task (finished unless `task`
 * says otherwise) and its card. */
export function atlasWork(
  engine: FakeEngine,
  id: string,
  card: Partial<ExecutionCard> & { title: string },
  task: Partial<TaskView> = {},
): ExecutionCard {
  const run: TaskView = {
    id,
    session_id: `job-${id}`,
    instruction: card.title,
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "PRIVATE run words",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0.1,
    created_at: 1800000000,
    updated_at: 1800000010,
    ...task,
  };
  engine.tasks.set(id, run);
  const work: ExecutionCard = {
    id,
    routine_id: null,
    origin: { kind: "event", id: `${id}-change` },
    // Made now, so a finished one is today's on Home.
    scheduled_at: Math.floor(Date.now() / 1000),
    task: run,
    files: [],
    followups: [],
    discussion: [],
    category: "answer",
    ...card,
  };
  engine.executions.set(id, work);
  return work;
}

/** A routine's run, its about line naming the routine. */
export function routineRun(
  engine: FakeEngine,
  id: string,
  routine: string,
  card: Partial<ExecutionCard> & { title: string },
  task: Partial<TaskView> = {},
): ExecutionCard {
  return atlasWork(
    engine,
    id,
    {
      routine_id: `routine-${id}`,
      origin: { kind: "routine", id: `routine-${id}` },
      about: { routine, item: null },
      ...card,
    },
    task,
  );
}

/** A file the work published, with its bytes. */
export function publishedFile(engine: FakeEngine, taskId: string, name: string): ArtifactView {
  const file: ArtifactView = {
    id: `file-${name}`,
    task_id: taskId,
    session_id: `job-${taskId}`,
    reply_id: null,
    name,
    kind: "markdown",
    media_type: "text/markdown",
    size: `bytes of ${name}`.length,
    digest: `d-${name}`,
    created_at: 1800000005,
  };
  engine.publishedFiles.set(file.id, file);
  engine.publishedBytes.set(file.id, new TextEncoder().encode(`bytes of ${name}`));
  return file;
}
