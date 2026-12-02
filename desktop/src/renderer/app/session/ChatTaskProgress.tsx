// A chat's long job as the user follows it, inside Atlas's reply: under what Atlas said, one line for
// where it stands and a campaign in one line, with Stop sending while it sends (`ChatTaskPlan`);
// never its plan as a checklist, which is Atlas's own working state, like its Tool steps
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md); under its words, only what needs
// the user as cards (`ChatTaskCards`): a pause Atlas made itself (Keep going, or Try again) and a
// step Atlas can't tell finished (a question card); a helper job's sign-in sits under the reply
// that started it (`HandOverCards.tsx`). No Stop or Continue on the line (live 2026-10-22): Escape
// or the message box's stop square stops Atlas's work, and writing in the chat steers it or
// carries a pause on. Helper jobs themselves, their engine words and internal execution costs stay
// out of chat, including developer builds. A plain chat, finished with no plan, shows nothing.
// Other pages keep the full task panel (DurableTaskPanel.tsx).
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
} from "../../components/card-frame";
import { DidItGoThrough } from "../cards/DidItGoThrough";
import { controlWords } from "../screen";
import type { Reply, TranscriptMessage } from "../../store/chat";
import type { ChatJob } from "./use-tasks";

/** A job not ended yet, waiting on the user included. */
const NOT_ENDED = new Set(["ready", "running", "waiting"]);

/** The job's standing line, under what the reply said. A read that failed is said only while the
 * chat is connected: out of reach, the banner or the chat's out-of-date line already says it. */
export function ChatTaskPlan({
  job,
  newest,
  connected,
}: {
  job: ChatJob;
  newest?: TranscriptMessage;
  connected: boolean;
}) {
  if (!job.task)
    return job.unreadable && connected ? (
      <p role="status" className="m-0 text-faint text-ink-3">
        Atlas couldn&apos;t read how this is going. Reconnecting will try again.
      </p>
    ) : null;
  // Held back by Forget everything, the job says so once: the run's ending already did in the
  // window that sent it, but not under an answer clicked on a card, nor after a reload.
  if (job.held)
    return newest?.role === "atlas" && says(newest, job.held) ? null : (
      <p role="status" className="m-0">
        {job.held}
      </p>
    );
  return <Plan task={job.task} helpers={job.helpers} refresh={job.refresh} />;
}

/** The reply's own words include `words`, as a part of their own. */
const says = (reply: Reply, words: string) =>
  reply.parts.some(
    (part) =>
      (part.kind === "text" && part.text.trim() === words) ||
      (part.kind === "message" && part.content.trim() === words),
  );

/** What of the job needs the user, under the reply's words: a pause Atlas made itself and a step
 * Atlas can't tell finished. */
export function ChatTaskCards({ job }: { job: ChatJob }) {
  const { task, helpers, refresh } = job;
  if (!task) return null;
  // Never from a read gone stale while Atlas is at work again (the user's words carried it on).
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
      {paused && <PauseCard key={`${task.id}:${task.updated_at}`} task={task} refresh={refresh} />}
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

/** Where the job stands in words, the rep's turn named for what it waits on. */
function standing(task: TaskView, helpers: TaskView[]): string {
  if (task.status === "completed") {
    const counts = task.todos?.counts ?? {};
    return (counts.pending ?? 0) + (counts.in_progress ?? 0) + (counts.blocked ?? 0) > 0
      ? "Partly done"
      : "Done";
  }
  if (task.status === "failed") return "Didn't finish";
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
  // A plain chat says nothing: the line shows for a campaign or a long job's note, for a job that
  // ended short (to carry it on), for one paused at its spending limit or waiting for its Atlas
  // mailboxes, and for a Check-in (to carry it on). A question, a card, a sign-in or a check has
  // its own card, which says it.
  const endedShort = task.status === "failed" || task.status === "stopped";
  const checkingIn = task.wait_reason === "check-in";
  // Atlas's own note of where a long job is, while it carries on; a Check-in's is its reply.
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

/** Stopping the job (`task.stop`, which also pauses its campaigns) or carrying a pause on
 * (`task.continue`), with what went wrong if the engine refused. */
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

/** A pause Atlas made itself (a Check-in, its step limit, its spending limit, getting stuck), as a
 * card under its words: why, in plain words, Dismiss to drop the job, and the key that carries it
 * on. Writing in the chat carries most of them on too; the key is there for every one. */
function PauseCard({ task, refresh }: { task: TaskView; refresh: () => void }) {
  const { busy, problem, act } = useJobAct(task, refresh);
  const said = waitWords(task.wait_reason);
  return (
    <CardFrame id={task.id} label={said}>
      <CardHead icon="info" kind={CARD_KIND.stuck} />
      <CardHeading>{said}</CardHeading>
      <p className="m-0 text-ink-2">
        {task.wait_reason === "budget"
          ? "Keep going lets Atlas spend more on this."
          : "Write in the chat to tell Atlas how to go on, or carry on as it was."}
      </p>
      <CardFoot>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("stop")}>
          Dismiss
        </Button>
        <CardMainKey disabled={busy} onClick={() => void act("continue")}>
          {STUCK_WAITS.has(task.wait_reason ?? "") ? "Try again" : "Keep going"}
        </CardMainKey>
      </CardFoot>
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink">
          {problem}
        </p>
      )}
    </CardFrame>
  );
}

const MODE_WORDS: Record<CampaignView["plan"]["mode"], string> = {
  research: "research only",
  draft: "drafts only",
  send: "sending",
};

/** A campaign in one line: its name, what it may do, how many people, and how it's going. */
/** A campaign in one line, with Stop sending while it still runs: Escape stops Atlas's own work
 * but never a campaign, which goes on by itself. */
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
