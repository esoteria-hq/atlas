// The cards a piece of Atlas's work makes that need the rep, each its own card with the work's
// about line and Not now: its stuck card, a Secure Form it waits on, and what each of its tasks (or their
// helpers) waits on: a question, a step to check, a sign-in, a check-in. Its approval cards are the
// approval store's, and its result card is ResultCard.
import { answerOf } from "../../api";
import { useEffect, useState } from "react";
import type { ExecutionCard, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { WAIT_MEANINGS } from "../../../contract/generated";
import { liveTasks, waitsOnRep } from "../../api/executions";
import { attempt } from "../../lib/attempt";
import { waitWords } from "../../lib/wait-words";
import { displayExecution } from "../../store/displayed-executions";
import { useTasks } from "../session/use-tasks";
import { DidItGoThrough } from "./DidItGoThrough";
import { type Answer, QuestionCard } from "./QuestionCard";
import { SecureFormCard } from "./SecureFormCard";
import { StuckCard } from "./StuckCard";
import { useCardAttention, type WorkNotNow } from "./use-card-attention";

export function WorkAsks({ work }: { work: ExecutionCard }) {
  // On screen, its cards acknowledge the work's notices (task-notifications.ts).
  useEffect(() => displayExecution(work.id), [work.id]);
  // Off a chat every ask has Not now, which sets the work aside until the morning.
  const attention = useCardAttention(work);
  const notNow: WorkNotNow = {
    press: attention.notNow,
    busy: attention.busy,
    problem: attention.problem,
  };
  const tasks = liveTasks(work);
  const forms = (work.secure_forms ?? []).filter(
    (form) => form.state === "waiting" || form.state === "uncertain",
  );
  return (
    <>
      {work.stuck_reason && work.stuck_fix && (
        <StuckCard
          work={work}
          task={work.task}
          happened={work.stuck_by_atlas ? work.communication : null}
          reason={work.stuck_reason}
          fix={work.stuck_fix}
        />
      )}
      {forms.map((form) => (
        <SecureFormCard key={form.id} form={form} from={work} notNow={notNow} />
      ))}
      {tasks.map((task) => (
        <TaskWaits key={task.id} work={work} root={task} notNow={notNow} />
      ))}
    </>
  );
}

/** What a task of the work and its helpers wait on, read with them. */
function TaskWaits({
  work,
  root,
  notNow,
}: {
  work: ExecutionCard;
  root: TaskView;
  notNow: WorkNotNow;
}) {
  const read = useTasks({ sessionId: null, taskId: root.id });
  const tasks = read.data?.tasks ?? [root];
  const refresh = () => void read.refetch();
  return (
    <>
      {tasks
        // A task waiting on its Secure Form waits on that card alone.
        .filter((task) => waitsOnRep(task, work) && !waitsOnForm(task, work))
        .map((task) => (
          <TaskWait
            key={`${task.id}:${task.updated_at}`}
            work={work}
            task={task}
            refresh={refresh}
            notNow={notNow}
          />
        ))}
    </>
  );
}

function TaskWait({
  work,
  task,
  refresh,
  notNow,
}: {
  work: ExecutionCard;
  task: TaskView;
  refresh: () => void;
  notNow: WorkNotNow;
}) {
  const wait = task.wait_reason ?? "";
  if (wait === "reconciliation")
    return (
      <>
        {(task.steps ?? [])
          .filter((step) => step.status !== "completed")
          .map((step) => (
            <DidItGoThrough
              key={step.call_id}
              task={task}
              step={step}
              from={work}
              work={work}
              refresh={refresh}
              notNow={notNow}
            />
          ))}
      </>
    );
  if (WAIT_MEANINGS[wait] === "question")
    return <WorkQuestionCard task={task} work={work} refresh={refresh} />;
  if (wait === "sign-in")
    return <StuckCard work={work} task={task} reason={(place) => place.signIn} fix="take_over" />;
  // A pause the work's own stuck card doesn't say: Continue is the task's carry-on
  // (`task.continue`), as the engine's Try again is for the work's own. Beside that card, which
  // already shows Atlas's words as what happened, it doesn't say them again.
  const own = ownWords(work, task);
  const said = work.stuck_by_atlas && own === work.communication ? null : own;
  return <StuckCard work={work} task={task} reason={said ?? waitWords(wait)} fix="continue" />;
}

function waitsOnForm(task: TaskView, work: ExecutionCard): boolean {
  return (work.secure_forms ?? []).some(
    (form) => (form.state === "waiting" || form.state === "uncertain") && form.task_id === task.id,
  );
}

/** Atlas's own words for where a routine's task stands; never a helper's or Atlas's own work's
 * private notes. */
function ownWords(work: ExecutionCard, task: TaskView): string | null {
  if (task.parent_id) return null;
  if (work.origin.kind !== "routine") return work.communication ?? null;
  return task.checkpoint || task.result || null;
}

/** A question the work's task asks, an Atlas card with Not now. */
function WorkQuestionCard({
  task,
  work,
  refresh,
}: {
  task: TaskView;
  work: ExecutionCard;
  refresh: () => void;
}) {
  const attention = useCardAttention(work);
  return (
    <TaskQuestionCard
      task={task}
      from={work}
      refresh={refresh}
      notNow={{
        press: (id) => attention.questionNotNow(id ?? null, task.id),
        dismiss: (id) => attention.questionDismiss(id ?? null, task.id),
        ...(work.own_work && { stopBringing: attention.stopBringing }),
        busy: attention.busy,
      }}
      problem={attention.problem}
    />
  );
}

/** A question a task asks outside a chat, answered through that task (`task.answer`); a pick
 * waits out the click's Undo first. */
export function TaskQuestionCard({
  task,
  from,
  refresh,
  notNow,
  problem: attentionProblem,
}: {
  task: TaskView;
  /** The work that asks, outside a chat: its about line and its Grow/Save/Answer tag. */
  from?: ExecutionCard;
  refresh: () => void;
  notNow?: {
    press: (question?: string | null) => void;
    dismiss: (question?: string | null) => void;
    /** Stop bringing these, behind More: on a question of Atlas's own work only. */
    stopBringing?: () => void;
    busy: boolean;
  };
  /** Why Not now didn't go. */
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
          question_id: questionId,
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
      problem={problem ?? attentionProblem}
      notNow={notNow}
    />
  );
}
