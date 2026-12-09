// The cards a piece of Atlas's work makes that need the user, each its own card with Not now.
import { useEffect } from "react";
import type { ExecutionCard, TaskView } from "../../../contract/generated";
import { WAIT_MEANINGS } from "../../../contract/generated";
import { liveTasks, waitsOnRep } from "../../api/executions";
import { waitWords } from "../../lib/wait-words";
import { displayExecution } from "../../store/displayed-executions";
import { useTasks } from "../session/use-tasks";
import { DidItGoThrough } from "./DidItGoThrough";
import { SecureFormCard } from "./SecureFormCard";
import { StuckCard } from "./StuckCard";
import { TaskQuestionCard } from "./TaskQuestionCard";
import { useCardAttention, type WorkNotNow } from "./use-card-attention";

export function WorkAsks({ work }: { work: ExecutionCard }) {
  useEffect(() => displayExecution(work.id), [work.id]);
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
  const own = ownWords(work, task);
  const said = work.stuck_by_atlas && own === work.communication ? null : own;
  return <StuckCard work={work} task={task} reason={said ?? waitWords(wait)} fix="continue" />;
}

function waitsOnForm(task: TaskView, work: ExecutionCard): boolean {
  return (work.secure_forms ?? []).some(
    (form) => (form.state === "waiting" || form.state === "uncertain") && form.task_id === task.id,
  );
}

function ownWords(work: ExecutionCard, task: TaskView): string | null {
  if (task.parent_id) return null;
  if (work.origin.kind !== "routine") return work.communication ?? null;
  return task.checkpoint || task.result || null;
}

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
