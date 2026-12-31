// A task's state, outcomes and cost, on the pages that follow a task outside chat (a meeting).
import { answerOf } from "../../api";
import { use, useState } from "react";
import { browserPlaceOf, type Screen, ScreenContext } from "../../store/screen";
import type { BrowserPlace, TaskStepView, TaskView } from "../../../contract/generated";
import { useStore } from "@nanostores/react";
import { placeWords } from "../screen";
import { useEngine } from "../../api/engine-context";
import { TaskCosts } from "./TaskCosts";
import { TaskTodos } from "./TaskTodos";
import { CampaignProgress } from "./CampaignProgress";
import { DidItGoThrough } from "../cards/DidItGoThrough";
import { TaskQuestionCard } from "../cards/TaskQuestionCard";
import { Button } from "../../components/ui/button";
import { useTasks } from "./use-tasks";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { continues, needsTheRep, waitWords } from "../../lib/wait-words";
import { STUCK_WAITS } from "../../api/executions";

function standing(task: TaskView): string {
  if (task.status === "running" || task.status === "ready") return "Working";
  if (task.status !== "waiting") return task.status === "completed" ? "Done" : cap(task.status);
  return waitWords(task.wait_reason);
}

function recorded(step: TaskStepView, task: TaskView): string {
  if (step.status === "completed") return step.did;
  if (step.status === "started" && task.status === "stopped") return `${step.doing} (stopped)`;
  const cut =
    step.status === "uncertain" || (step.status === "started" && task.status === "failed");
  return cut ? `${step.doing} (it may not have finished)` : step.doing;
}

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const developer = () => window.atlas?.developer === true;

const SUBAGENT_TYPE_LABELS: Record<string, string> = {
  codeExplorer: "Code explorer",
  executor: "Executor",
  clone: "Clone",
  knowledgeWork: "Knowledge work",
  computerUse: "Browser",
  userComputerUse: "Your computer",
  watchVideo: "Video",
  videoReview: "Video review",
  listenAudio: "Audio",
  proactiveResearcher: "Researcher",
};

function subagentTypeLabel(type: string | null | undefined): string | null {
  if (!type) return null;
  return SUBAGENT_TYPE_LABELS[type] ?? null;
}

function subagentsSummary(children: TaskView[]): string {
  const working = children.filter(
    (child) => !child.superseded && (child.status === "running" || child.status === "ready"),
  ).length;
  const done = children.filter((child) => !child.superseded && child.status === "completed").length;
  const parts = [`Subagents · ${children.length}`];
  if (working > 0) parts.push(`${working} working`);
  if (done > 0) parts.push(`${done} done`);
  return parts.join(" · ");
}

export function DurableTaskPanel({
  sessionId,
  showResult = false,
  taskId,
  running = false,
  privateProgress = false,
}: {
  sessionId: string | null;
  privateProgress?: boolean;
  showResult?: boolean;
  taskId?: string;
  running?: boolean;
}) {
  const read = useTasks({ sessionId, taskId, running });
  const tasks = read.data?.tasks ?? [];
  const task = taskId ? tasks.find((t) => t.id === taskId) : tasks.find((t) => !t.parent_id);
  if (!task)
    return read.isError ? (
      <p role="status">Task progress could not be read. Reconnecting will try again.</p>
    ) : null;
  const steps = task.steps ?? [];
  const children = tasks.filter((t) => t.parent_id === task.id);
  return (
    <section
      aria-label="Task progress"
      className="flex flex-col gap-2.5 rounded-sheet bg-paper p-4 text-meta text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <output
          aria-live="polite"
          className={cn(
            "font-medium text-ink",
            task.status === "running" && "working",
            task.status === "waiting" && needsTheRep(task.wait_reason) && "needs",
          )}
        >
          {standing(task)}
        </output>
        {developer() && (
          <p className="m-0 ml-auto text-faint text-ink-3 tabular-nums">
            Usage and estimates: ${task.spent_usd.toFixed(2)}
          </p>
        )}
      </div>
      {!privateProgress && !!task.checkpoint && (
        <div aria-label="Task checkpoint" className="whitespace-pre-wrap">
          {task.checkpoint}
        </div>
      )}
      {developer() && !!task.reserved_usd && (
        <p className="m-0 text-faint text-ink-3">
          Reserved or awaiting billing confirmation: ${task.reserved_usd.toFixed(2)}
        </p>
      )}
      {!privateProgress && !!steps.length && (
        <ol aria-label="Recorded task steps" className="m-0 flex flex-col gap-1 pl-4 text-ink-2">
          {steps.map((step) => (
            <li key={step.call_id}>
              {recorded(step, task)}
              {step.summary && `: ${step.summary}`}
            </li>
          ))}
        </ol>
      )}
      {!privateProgress && showResult && task.result && (
        <div aria-label="Task result" className="whitespace-pre-wrap">
          {task.result}
        </div>
      )}
      {!privateProgress && task.todos && task.todos.total > 0 && (
        <TaskTodos
          key={`${task.id}-${task.todos.revision}`}
          taskId={task.id}
          preview={task.todos}
        />
      )}
      {(task.campaigns ?? []).map((campaign) => (
        <CampaignProgress key={campaign.id} campaign={campaign} />
      ))}
      {developer() && <TaskCosts taskId={task.id} />}
      {children.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="m-0 text-faint text-ink-3">{subagentsSummary(children)}</p>
          <ul aria-label="Subagents" className="m-0 flex list-none flex-col gap-2 p-0">
            {children.map((child) => {
              const typeLabel = subagentTypeLabel(child.subagent_type);
              const isWorking =
                !child.superseded && (child.status === "running" || child.status === "ready");
              return (
                <li key={child.id} className="flex flex-col gap-1 border-l-2 border-hair pl-3">
                  <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                    {!privateProgress && (
                      <span className="font-medium text-ink">
                        {child.description || child.instruction}
                      </span>
                    )}
                    {typeLabel && (
                      <span className="rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint text-ink-3">
                        {typeLabel}
                      </span>
                    )}
                    <span
                      className={cn(
                        "text-faint",
                        isWorking ? "font-medium text-ink" : "text-ink-3",
                      )}
                    >
                      {child.superseded ? "Superseded by your correction" : standing(child)}
                    </span>
                  </div>
                  {!privateProgress && child.result && !child.superseded && (
                    <p className="m-0 whitespace-pre-wrap text-meta text-ink-2">{child.result}</p>
                  )}
                  {!child.superseded && (
                    <>
                      {!privateProgress && child.todos && child.todos.total > 0 && (
                        <TaskTodos
                          key={`${child.id}-${child.todos.revision}`}
                          taskId={child.id}
                          preview={child.todos}
                        />
                      )}
                      <TaskSignIn task={child} />
                      <TaskAsks task={child} refresh={() => void read.refetch()} />
                      <TaskControls task={child} refresh={() => void read.refetch()} />
                    </>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <TaskSignIn task={task} />
      <TaskAsks task={task} refresh={() => void read.refetch()} />
      <TaskControls key={task.id} task={task} refresh={() => void read.refetch()} />
    </section>
  );
}

function TaskAsks({ task, refresh }: { task: TaskView; refresh: () => void }) {
  if (task.status !== "waiting") return null;
  if (task.wait_reason === "answer") return <TaskQuestionCard task={task} refresh={refresh} />;
  if (task.wait_reason !== "reconciliation") return null;
  return (
    <>
      {(task.steps ?? [])
        .filter((step) => step.status !== "completed")
        .map((step) => (
          <DidItGoThrough key={step.call_id} task={task} step={step} refresh={refresh} />
        ))}
    </>
  );
}

function TaskSignIn({ task }: { task: TaskView }) {
  const screen = use(ScreenContext);
  if (task.wait_reason !== "sign-in" || !screen) return null;
  return (
    <Button
      variant="primary"
      size="sm"
      onClick={() => {
        screen.signIn(task.session_id, task.id);
        void screen.takeOver(true);
      }}
    >
      {task.human_control?.purpose === "manual"
        ? "Inspect for task"
        : task.human_control?.purpose === "verification"
          ? "Verify for task"
          : task.parent_id
            ? "Sign in for subagent"
            : "Sign in for task"}
    </Button>
  );
}

function SignInHint() {
  const screen = use(ScreenContext);
  return screen ? <SignInHintOn screen={screen} /> : <SignInHintFromEngine />;
}

function SignInHintFromEngine() {
  const browser = useStore(browserPlaceOf(useEngine()).$place);
  return <SignInWords browser={browser} />;
}

function SignInHintOn({ screen }: { screen: Screen }) {
  return <SignInWords browser={useStore(screen.$screen).browser} />;
}

function SignInWords({ browser }: { browser: BrowserPlace | null }) {
  return <p className="m-0 basis-full text-faint text-ink-3">{placeWords(browser).signInHint}</p>;
}

function TaskControls({ task, refresh }: { task: TaskView; refresh: () => void }) {
  const engine = useEngine();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(action: "continue" | "stop") {
    setBusy(true);
    setError(null);
    const sent = await attempt(
      engine
        .once(action === "stop" ? "task.stop" : "task.continue", {
          task_id: task.id,
        })
        .then(answerOf),
    );
    if (!sent.ok)
      setError(sent.error instanceof Error ? sent.error.message : "The task could not be updated.");
    else if (!sent.value.accepted) setError("The task changed. Refresh and try again.");
    else refresh();
    setBusy(false);
  }
  const canContinue =
    ["stopped", "failed", "waiting"].includes(task.status) && continues(task.wait_reason);
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {canContinue && (
        <Button size="sm" variant="primary" disabled={busy} onClick={() => void act("continue")}>
          {STUCK_WAITS.has(task.wait_reason ?? "") ? "Try again" : "Continue task"}
        </Button>
      )}
      {(["ready", "running", "waiting"].includes(task.status) ||
        task.campaigns?.some(
          (campaign) => !["stopped", "completed"].includes(campaign.status),
        )) && (
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("stop")}>
          {["ready", "running", "waiting"].includes(task.status)
            ? "Stop this"
            : "Stop campaign work"}
        </Button>
      )}
      {task.wait_reason === "answer" && (
        <p className="m-0 basis-full text-faint text-ink-3">
          Answer the questions above to continue this task.
        </p>
      )}
      {task.wait_reason === "sign-in" && <SignInHint />}
      {error && (
        <p role="alert" className="m-0 basis-full font-medium text-ink">
          {error}
        </p>
      )}
    </div>
  );
}
