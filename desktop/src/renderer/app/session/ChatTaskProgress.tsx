// A chat's long job as the user follows it, inside Atlas's reply; never its plan as a checklist
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { answerOf } from "../../api";
import { useState } from "react";
import type { CampaignView, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { continues, waitWords, WORKING_WAITS } from "../../lib/wait-words";
import { STUCK_WAITS } from "../../api/executions";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
  CardStatePill,
} from "../../components/card-frame";
import { DidItGoThrough } from "../cards/DidItGoThrough";
import { controlWords } from "../screen";
import type { Reply, TranscriptMessage } from "../../store/chat";
import { LimitCard } from "./LimitCard";
import type { ChatJob } from "./use-tasks";

const NOT_ENDED = new Set(["ready", "running", "waiting"]);

export function ChatTaskPlan({
  job,
  newest,
  connected,
}: {
  job: ChatJob;
  newest?: TranscriptMessage | undefined;
  connected: boolean;
}) {
  if (!job.task)
    return job.unreadable && connected ? (
      <p role="status" className="m-0 text-faint text-ink-3">
        Atlas couldn&apos;t read how this is going. Reconnecting will try again.
      </p>
    ) : null;
  if (job.held)
    return newest?.role === "atlas" && says(newest, job.held) ? null : (
      <p role="status" className="m-0">
        {job.held}
      </p>
    );
  if (
    (job.task.campaigns ?? []).length === 0 &&
    newest?.role === "atlas" &&
    ((job.task.status === "failed" && Boolean(newest.error)) ||
      (job.task.status === "stopped" && newest.status === "interrupted"))
  )
    return null;
  return <Plan task={job.task} helpers={job.helpers} refresh={job.refresh} />;
}

const says = (reply: Reply, words: string) =>
  reply.parts.some(
    (part) =>
      (part.kind === "text" && part.text.trim() === words) ||
      (part.kind === "message" && part.content.trim() === words),
  );

export function ChatTaskCards({ job }: { job: ChatJob }) {
  const { task, helpers, refresh } = job;
  if (!task) return null;
  const paused =
    !job.working &&
    task.status === "waiting" &&
    !!task.wait_reason &&
    continues(task.wait_reason) &&
    !WORKING_WAITS.has(task.wait_reason);
  const unsure = [task, ...helpers].filter(
    (t) => t.status === "waiting" && t.wait_reason === "reconciliation",
  );
  return (
    <>
      {paused &&
        (task.plan_limit ? (
          <LimitCard key={task.id} task={task} waits={task.plan_limit} refresh={refresh} />
        ) : (
          <PauseCard key={`${task.id}:${task.updated_at}`} task={task} refresh={refresh} />
        ))}
      {unsure.flatMap((t) =>
        (t.steps ?? [])
          .filter((step) => step.status !== "completed")
          .map((step) => (
            <DidItGoThrough
              key={`${t.id}:${step.call_id}`}
              task={t}
              step={step}
              refresh={refresh}
            />
          )),
      )}
    </>
  );
}

function standing(task: TaskView, helpers: TaskView[]): string {
  if (task.status === "completed") {
    const counts = task.todos?.counts ?? {};
    return (counts.pending ?? 0) + (counts.in_progress ?? 0) + (counts.blocked ?? 0) > 0
      ? "Partly done"
      : "Done";
  }
  if (task.status === "failed") return "Reply interrupted";
  if (task.status === "stopped") return "Stopped";
  const waits = [task, ...helpers]
    .filter((t) => t.status === "waiting")
    .map((t) => t.wait_reason ?? "");
  if (waits.includes("sign-in"))
    return controlWords(
      [task, ...helpers].find((each) => each.status === "waiting" && each.wait_reason === "sign-in")
        ?.human_control?.purpose,
    ).waiting;
  if (waits.includes("reconciliation")) return "Waiting for you to check something";
  if (waits.includes("answer") || waits.includes("question")) return "Waiting for your answer";
  if (waits.includes("approval")) return "Waiting for your yes on a card";
  if (waits.includes("budget")) return "Paused at its spending limit";
  if (waits.includes("mailboxes")) return "Waiting for the Atlas mailboxes to get ready";
  if (task.wait_reason === "check-in") return "Atlas is checking in";
  if (task.status === "waiting" && !WORKING_WAITS.has(task.wait_reason ?? "")) return "Waiting";
  return "Working";
}

function Plan({
  task,
  helpers,
  refresh,
}: {
  task: TaskView;
  helpers: TaskView[];
  refresh: () => void;
}) {
  const campaigns = task.campaigns ?? [];
  const words = standing(task, helpers);
  const active = NOT_ENDED.has(task.status);
  const endedShort = task.status === "failed" || task.status === "stopped";
  const checkingIn = task.wait_reason === "check-in";
  const note = active && task.checkpoint && !checkingIn ? task.checkpoint : null;
  if (
    campaigns.length === 0 &&
    !note &&
    !endedShort &&
    task.wait_reason !== "budget" &&
    task.wait_reason !== "mailboxes" &&
    !checkingIn
  )
    return null;
  return (
    <section aria-label="Task progress" className="flex flex-col gap-2">
      <header className="flex items-center justify-between gap-3 text-meta text-ink-3">
        <span>
          <output
            aria-live="polite"
            className={cn("font-medium text-ink", task.status === "running" && "working")}
          >
            {words}
          </output>
        </span>
      </header>
      {note && <p className="m-0 text-meta whitespace-pre-wrap text-ink-3">{note}</p>}
      {campaigns.map((campaign) => (
        <CampaignLine key={campaign.id} campaign={campaign} task={task} refresh={refresh} />
      ))}
    </section>
  );
}

function useJobAct(task: TaskView, refresh: () => void) {
  const engine = useEngine();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  async function act(action: "continue" | "stop") {
    setBusy(true);
    setProblem(null);
    const sent = await attempt(
      engine
        .once(action === "stop" ? "task.stop" : "task.continue", {
          task_id: task.id,
        })
        .then(answerOf),
    );
    if (!sent.ok)
      setProblem(
        sent.error instanceof Error ? sent.error.message : "Atlas couldn't do that just now.",
      );
    else if (!sent.value.accepted) setProblem("It changed in the meantime. Try again.");
    else refresh();
    setBusy(false);
  }
  return { busy, problem, act };
}

function PauseCard({ task, refresh }: { task: TaskView; refresh: () => void }) {
  const { busy, problem, act } = useJobAct(task, refresh);
  const said = waitWords(task.wait_reason);
  return (
    <CardFrame id={task.id} label={said} compact>
      <CardHead
        icon="info"
        kind={CARD_KIND.stuck}
        tag={<CardStatePill state={{ word: "Paused", tone: "stopped" }} />}
      />
      <div className="flex flex-col gap-0.5">
        <CardHeading>{said}</CardHeading>
        <p className="m-0 text-meta text-ink-2">
          {task.wait_reason === "budget"
            ? "Keep going lets Atlas spend more on this."
            : "Write in the chat to tell Atlas how to go on, or carry on as it was."}
        </p>
      </div>
      {problem && <CardProblem>{problem}</CardProblem>}
      <CardFoot>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("stop")}>
          Dismiss
        </Button>
        <CardMainKey disabled={busy} onClick={() => void act("continue")}>
          {STUCK_WAITS.has(task.wait_reason ?? "") ? "Try again" : "Keep going"}
        </CardMainKey>
      </CardFoot>
    </CardFrame>
  );
}

const MODE_WORDS: Record<CampaignView["plan"]["mode"], string> = {
  research: "research only",
  draft: "drafts only",
  send: "sending",
};

function CampaignLine({
  campaign,
  task,
  refresh,
}: {
  campaign: CampaignView;
  task: TaskView;
  refresh: () => void;
}) {
  const { busy, problem, act } = useJobAct(task, refresh);
  const runs = !["stopped", "completed"].includes(campaign.status);
  const { plan, progress } = campaign;
  const sent = progress.sent ?? 0;
  const replied = progress.replied ?? 0;
  const going =
    campaign.status === "completed"
      ? "finished"
      : sent > 0
        ? `${sent} sent${replied > 0 ? ` · ${replied} replied` : ""}`
        : "nothing sent yet";
  return (
    <section
      aria-label={`Campaign: ${plan.name}`}
      className="flex flex-col gap-0.5 text-meta text-ink-3"
    >
      <p className="m-0 flex flex-wrap items-center gap-x-3">
        <span>
          Campaign <b className="font-medium text-ink">{plan.name}</b> · {MODE_WORDS[plan.mode]} ·{" "}
          {plan.desired_count} people · {going}
        </span>
        {runs && (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("stop")}>
            {plan.mode === "send" ? "Stop sending" : "Stop campaign"}
          </Button>
        )}
      </p>
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink">
          {problem}
        </p>
      )}
      {campaign.blockers.map((blocker) => (
        <p key={blocker} className="m-0 text-faint">
          {blocker}
        </p>
      ))}
    </section>
  );
}
