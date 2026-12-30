// An Atlas card's Not now and Dismiss, and Pause, Stop, Resume and Stop
// bringing these (`track`: its Open item's checks paused, stopped or running again, or a rule kept
// in Preferences; the card stays), through its work's own identity
// (`execution.attention`): Not now sets the card aside until the rep's next morning (the engine
// works out when, and a toast says it), Dismiss removes it for good, taking the approval cards
// its work prepared along, so the approval list is read again. Neither approves an action or
// closes what the work still owes; a refusal says the engine's reason and leaves the card as it
// was. A Dismiss of Atlas's own work where Needs you or Home drew it asks why in its place
// (`DismissReasons`). A Stop takes the card off at once and ends the work only when its note has
// gone, so it can be taken back as a Not now can (`store/stopping.ts`); it asks no reasons.
import { use, useState } from "react";
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { letGo } from "../../store/found-today";
import type {
  ApprovalCard,
  DiscoveryStatus,
  ExecutionCard,
  ExecutionListResult,
} from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { DISMISSED, EXECUTIONS } from "../../api/executions";
import { FIRST_DISCOVERY } from "../../api/first-discovery";
import { useRepZone } from "../../api/settings";
import type { MoreItem } from "../../components/card-more";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useApprovals } from "../../store/approvals";
import { useNavigator } from "../../store/nav";
import { toastSetAside } from "./set-aside-toast";
import { askWhy } from "../../store/dismiss-reasons";
import { stopAfterNote } from "../../store/stopping";
import { ReasonPlaceContext } from "./DismissReasons";
import { useCardRequest } from "./use-card-request";

const TRACKED = {
  pause_tracking: "Paused. Atlas stops checking on this until you resume it.",
  stop_tracking: "Stopped. Atlas won't follow this or ask about it again until you resume it.",
  resume_tracking: "Resumed. Atlas is looking at this again.",
  stop_bringing: "Got it. Atlas won't bring cards like this.",
} as const;

const NOT_KEPT_RULE = "Atlas couldn't keep that rule. Nothing changed.";

export function useStopBringingMore(card: ApprovalCard): MoreItem[] {
  const engine = useEngine();
  const [busy, setBusy] = useState(false);
  const work = card.place === "chat" || !card.own_work ? null : card.execution_id;
  if (!work) return [];
  const run = async () => {
    setBusy(true);
    const kept = await attempt(
      engine.once("execution.attention", { task_id: work, action: "stop_bringing" }).then(answerOf),
    );
    setBusy(false);
    toast(kept.ok && kept.value.accepted ? TRACKED.stop_bringing : NOT_KEPT_RULE);
  };
  return [{ label: STOP_BRINGING, run: () => void run(), disabled: busy }];
}

export const STOP_BRINGING = "Stop bringing these";
export const STOP_TASK = "Stop this task";
const NOT_TAKEN = {
  not_now: "Atlas couldn't set this card aside. It stays as it was.",
  dismiss: "Atlas couldn't take this card off. It stays as it was.",
} as const;

export interface WorkNotNow {
  press: () => void;
  busy: boolean;
  problem: string | null;
}

export function useCardAttention(work: ExecutionCard | null) {
  const engine = useEngine();
  const nav = useNavigator();
  const queries = useQueryClient();
  const approvals = useApprovals();
  const zone = useRepZone();
  const { busy, problem, request } = useCardRequest();
  const place = use(ReasonPlaceContext);
  async function change(
    action: "not_now" | "dismiss",
    question?: { id: string | null; task: string },
    asksWhy = true,
  ): Promise<boolean> {
    if (!work) return false;
    const notTaken = NOT_TAKEN[action];
    const asked = question ? { question_id: question.id, question_task_id: question.task } : {};
    const attend = (to: typeof action | "back_now") =>
      engine.once("execution.attention", { task_id: work.id, action: to, ...asked }).then(answerOf);
    const bringBack = async () => {
      if (!(await attend("back_now")).accepted) throw new Error("Not brought back.");
      await queries.invalidateQueries({ queryKey: EXECUTIONS });
    };
    return request(async () => {
      const before = queries.getQueryData<ExecutionListResult>(EXECUTIONS);
      const { accepted, until_at } = await attend(action);
      if (!accepted) throw new Error(notTaken);
      if (action === "dismiss" && asksWhy && place && work.own_work)
        askWhy({ card: "atlas", ids: [work.id], heading: work.title, place });
      letGo(work.id, zone);
      const current = nav.$nav.get();
      if (current.section === "approvals" && current.id === work.id) nav.replace("approvals");
      if (until_at) toastSetAside(until_at, zone, bringBack);
      if (before) {
        queries.setQueryData<ExecutionListResult>(EXECUTIONS, {
          ...before,
          cards: before.cards.filter((card) => card.id !== work.id),
        });
      }
      if (action === "dismiss") {
        approvals.refresh();
        void queries.invalidateQueries({ queryKey: DISMISSED });
      }
      const unseenDiscovery = queries
        .getQueryData<DiscoveryStatus>(FIRST_DISCOVERY)
        ?.findings?.some((finding) => finding.task_id === work.id && finding.seen_at === null);
      if (unseenDiscovery) {
        await engine.once("discovery.seen", { task_id: work.id }).catch(() => {});
        void queries.invalidateQueries({ queryKey: FIRST_DISCOVERY });
      }
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    }, notTaken);
  }
  function stopWork(question?: { id: string | null; task: string }) {
    if (!work) return;
    const { section } = nav.$nav.get();
    stopAfterNote(
      work.id,
      work.title,
      async () => {
        if (!(await change("dismiss", question, false))) toast(NOT_TAKEN.dismiss);
      },
      // Taken back where it was stopped, it is open again with the focus in it.
      () => {
        if (section === "approvals" && nav.$nav.get().section === section)
          nav.go("approvals", { id: work.id, tab: work.id });
      },
    );
  }
  async function track(action: keyof typeof TRACKED) {
    if (!work) return;
    const notTaken = "Atlas couldn't do that. The card stays as it was.";
    const nextTracking =
      action === "pause_tracking"
        ? "paused"
        : action === "stop_tracking"
          ? "stopped"
          : action === "resume_tracking"
            ? "active"
            : null;
    await request(async () => {
      const { accepted } = await engine
        .once("execution.attention", {
          task_id: work.id,
          action,
        })
        .then(answerOf);
      if (!accepted) throw new Error(notTaken);
      if (nextTracking) {
        queries.setQueryData<ExecutionListResult>(EXECUTIONS, (now) =>
          now
            ? {
                ...now,
                cards: now.cards.map((card) =>
                  card.id === work.id ? { ...card, tracking: nextTracking } : card,
                ),
              }
            : now,
        );
      }
      toast(TRACKED[action]);
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    }, notTaken);
  }
  return {
    busy,
    problem,
    pause: () => void track("pause_tracking"),
    stop: () => void track("stop_tracking"),
    resume: () => void track("resume_tracking"),
    stopBringing: () => void track("stop_bringing"),
    notNow: () => void change("not_now"),
    dismiss: () => void change("dismiss"),
    questionNotNow: (id: string | null, task: string) => void change("not_now", { id, task }),
    stopWork: () => stopWork(),
    questionStop: (id: string | null, task: string) => stopWork({ id, task }),
  };
}
