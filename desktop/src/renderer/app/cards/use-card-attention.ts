// An Atlas card's Not now and Dismiss (GLOSSARY: Card attention), and Pause, Stop, Resume and Stop
// bringing these (`track`: its Open item's checks paused, stopped or running again, or a rule kept
// in Preferences; the card stays), through its work's own identity
// (`execution.attention`): Not now sets the card aside until the rep's next morning (the engine
// works out when, and a toast says it), Dismiss removes it for good, taking the approval cards
// its work prepared along, so the approval list is read again. Neither approves an action or
// closes what the work still owes; a refusal says the engine's reason and leaves the card as it
// was. A Dismiss of Atlas's own work where Needs you or Home drew it asks why in its place
// (`DismissReasons`).
import { use, useState } from "react";
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { letGo } from "../../store/found-today";
import type { ApprovalCard, ExecutionCard } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import { DISMISSED, EXECUTIONS } from "../../api/executions";
import { useRepZone } from "../../api/settings";
import type { MoreItem } from "../../components/card-more";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useApprovals } from "../../store/approvals";
import { useNavigator } from "../../store/nav";
import { toastSetAside } from "./set-aside-toast";
import { askWhy } from "../../store/dismiss-reasons";
import { ReasonPlaceContext } from "./DismissReasons";
import { useCardRequest } from "./use-card-request";

// What a toast says once Pause, Stop, Resume or Stop bringing these took.
const TRACKED = {
  pause_tracking: "Paused. Atlas stops checking on this until you resume it.",
  stop_tracking: "Stopped. Atlas won't follow this or ask about it again until you resume it.",
  resume_tracking: "Resumed. Atlas is looking at this again.",
  stop_bringing: "Got it. Atlas won't bring cards like this.",
} as const;

const NOT_KEPT_RULE = "Atlas couldn't keep that rule. Nothing changed.";

/** Stop bringing these behind More on an approval card Atlas's own work proposed: the rule names
 * that work's card. None on any other card, a chat's above all. */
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

/** The menu's and the reasons' word for it. */
export const STOP_BRINGING = "Stop bringing these";

/** An ask of the work's own Not now off a chat (a did-it-go-through card, a Secure Form): it sets
 * the work aside until the morning; why it didn't, in `problem`. */
export interface WorkNotNow {
  press: () => void;
  busy: boolean;
  problem: string | null;
}

/** The card's Not now and Dismiss; none for a card no work of Atlas's owns (`work` null). */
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
  ) {
    if (!work) return;
    const notTaken =
      action === "not_now"
        ? "Atlas couldn't set this card aside. It stays as it was."
        : "Atlas couldn't take this card off. It stays as it was.";
    const asked = question ? { question_id: question.id, question_task_id: question.task } : {};
    const attend = (to: typeof action | "back_now") =>
      engine.once("execution.attention", { task_id: work.id, action: to, ...asked }).then(answerOf);
    const bringBack = async () => {
      if (!(await attend("back_now")).accepted) throw new Error("Not brought back.");
      await queries.invalidateQueries({ queryKey: EXECUTIONS });
    };
    await request(async () => {
      const { accepted, until_at } = await attend(action);
      if (!accepted) throw new Error(notTaken);
      if (action === "dismiss" && place && work.own_work)
        askWhy({ card: "atlas", ids: [work.id], heading: work.title, place });
      // Set aside or dismissed: Home's kept copy of today's Findings lets it go (R116).
      letGo(work.id);
      const current = nav.$nav.get();
      if (current.section === "approvals" && current.id === work.id) nav.replace("approvals");
      if (until_at) toastSetAside(until_at, zone, bringBack);
      if (action === "dismiss") {
        approvals.refresh();
        void queries.invalidateQueries({ queryKey: DISMISSED });
      }
      await queries.invalidateQueries({ queryKey: EXECUTIONS });
    }, notTaken);
  }
  async function track(action: keyof typeof TRACKED) {
    if (!work) return;
    const notTaken = "Atlas couldn't do that. The card stays as it was.";
    await request(async () => {
      const { accepted } = await engine
        .once("execution.attention", {
          task_id: work.id,
          action,
        })
        .then(answerOf);
      if (!accepted) throw new Error(notTaken);
      toast(TRACKED[action]);
      await queries.invalidateQueries({ queryKey: EXECUTIONS });
    }, notTaken);
  }
  return {
    busy,
    problem,
    pause: () => void track("pause_tracking"),
    stop: () => void track("stop_tracking"),
    resume: () => void track("resume_tracking"),
    /** Offered only on a card of Atlas's own work (`work.own_work`). */
    stopBringing: () => void track("stop_bringing"),
    notNow: () => void change("not_now"),
    dismiss: () => void change("dismiss"),
    questionNotNow: (id: string | null, task: string) => void change("not_now", { id, task }),
    questionDismiss: (id: string | null, task: string) => void change("dismiss", { id, task }),
  };
}
