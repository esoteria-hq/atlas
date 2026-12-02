// The fake engine's card attention, as atlas/api/card_attention.py keeps it: Not now sets an Atlas
// card or an approval card aside until 8am the next morning (this computer's, standing in for the
// rep's time zone) and answers when; Dismiss removes an Atlas card for good, taking the approval
// cards its work prepared along (every socket hears them go); What Atlas did lists what the rep
// dismissed (`trail.dismissed`) and Bring back returns it (`trail.bring_back`), an Atlas card with
// the approval cards its Dismiss took; the user's reason on a Dismiss of Atlas's own work is kept
// (`trail.dismiss_reason`, `reasons`), and Stop bringing these is a rule (`rules`). `morningCame` is
// the recovery loop at 8am.
import {
  RPC_ERROR_CODES,
  type ApprovalCard,
  type CardAttentionAction,
  type CardDismissReason,
  type DismissedCard,
  type OpenItemTracking,
  type RpcFailure,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

/** The first 8am on this computer's clock after `now` (seconds). */
export function nextMorning(now = Date.now() / 1000): number {
  const morning = new Date(now * 1000);
  morning.setHours(8, 0, 0, 0);
  if (morning.getTime() / 1000 <= now) morning.setDate(morning.getDate() + 1);
  return morning.getTime() / 1000;
}

/** The Open item's tracking after Pause, Stop or Resume; null for any other action. */
function trackingAfter(action: CardAttentionAction): OpenItemTracking | null {
  switch (action) {
    case "pause_tracking":
      return "paused";
    case "stop_tracking":
      return "stopped";
    case "resume_tracking":
      return "active";
    default:
      return null;
  }
}

const refused = (message: string): RpcFailure["error"] => ({
  code: RPC_ERROR_CODES.INVALID_PARAMS,
  message,
});

export class FakeCardAttention {
  /** What the rep dismissed, newest first. */
  dismissed: DismissedCard[] = [];
  /** False: Bring back answers not accepted, the card left as it was. */
  bringsBack = true;
  /** Each reason the engine kept, in the order given. */
  reasons: { card: string; id: string; reason: CardDismissReason }[] = [];
  /** The Preferences Stop bringing these kept, by the heading of the work's card. */
  rules: string[] = [];
  /** The failed cards the user took off: they take a reason, and What Atlas did lists none. */
  readonly failedOff = new Set<string>();
  /** The approval cards each Atlas card's Dismiss took along, by its id. */
  private readonly taken = new Map<string, string[]>();

  constructor(private readonly engine: FakeEngine) {}

  /** Whether the card is set aside now. */
  static aside(card: { set_aside_until?: number | null }): boolean {
    return !!card.set_aside_until && card.set_aside_until > Date.now() / 1000;
  }

  /** `approval.decide {decision: "not_now"}`: the waiting card is set aside, still waiting. */
  notNow(card: ApprovalCard): ApprovalCard {
    card.set_aside_until = nextMorning();
    this.changed(card);
    return structuredClone(card);
  }

  /** `approval.decide {decision: "back_now"}`: the card set aside waits again at once. */
  backNow(card: ApprovalCard): ApprovalCard {
    card.set_aside_until = null;
    this.changed(card);
    return structuredClone(card);
  }

  /** The morning came: every card set aside is back, and each approval card shown again. */
  morningCame(): void {
    for (const work of this.engine.executions.values()) work.set_aside_until = null;
    for (const card of this.engine.cards.values()) {
      if (!card.set_aside_until) continue;
      card.set_aside_until = null;
      this.changed(card);
    }
  }

  /** The approval card was dismissed by the rep: listed on its own, or (`withCard`) taken along
   * by that Atlas card's Dismiss, unlisted, to come back with it. */
  dismissedApproval(card: ApprovalCard, withCard?: string): void {
    if (withCard) this.taken.set(withCard, [...(this.taken.get(withCard) ?? []), card.id]);
    else this.record({ card: "approval", id: card.id, heading: card.heading || card.summary });
  }

  private record(card: Omit<DismissedCard, "dismissed_at">): void {
    this.dismissed = [{ ...card, dismissed_at: Date.now() / 1000 }, ...this.dismissed];
  }

  private changed(card: ApprovalCard): void {
    this.engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
  }

  private stopWork(id: string): void {
    const work = this.engine.executions.get(id);
    const task = this.engine.tasks.get(id);
    if (!work || !task) return;
    Object.assign(task, { status: "stopped", wait_reason: null });
    Object.assign(work, { task, stuck_reason: null, stuck_fix: null, needs_you: false });
  }

  private dismissWork(id: string): void {
    const work = this.engine.executions.get(id);
    if (!work) return;
    work.dismissed = true;
    work.set_aside_until = null;
    this.record({ card: "atlas", id, heading: work.title });
    for (const review of work.reviews ?? []) {
      const card = this.engine.cards.get(review.id);
      if (card?.status !== "pending") continue;
      card.status = "dismissed";
      this.dismissedApproval(card, id);
      this.changed(card);
    }
  }

  private bringBack(kind: DismissedCard["card"], id: string): string | null {
    if (!this.dismissed.some((each) => each.card === kind && each.id === id))
      return "This card isn't dismissed.";
    if (kind === "approval" && !this.engine.cards.has(id)) return "This card is no longer kept.";
    this.dismissed = this.dismissed.filter((each) => each.id !== id);
    if (kind === "approval") return this.waitingAgain(id);
    const work = this.engine.executions.get(id);
    if (work) work.dismissed = false;
    for (const card of this.taken.get(id) ?? []) this.waitingAgain(card);
    this.taken.delete(id);
    return null;
  }

  private waitingAgain(id: string): null {
    const card = this.engine.cards.get(id);
    if (card) {
      card.status = "pending";
      this.changed(card);
    }
    return null;
  }

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "execution.attention" | "trail.dismissed" | "trail.bring_back" | "trail.dismiss_reason"
  > = {
    "execution.attention": ({ task_id, action }, { answer, refuse }) => {
      // Refused as atlas/store/execution_attention.py refuses, in its words.
      const work = this.engine.executions.get(task_id);
      if (!work || !this.engine.tasks.has(task_id))
        return refuse(refused("This card is no longer kept."));
      if (action === "not_now") {
        work.set_aside_until = nextMorning();
        return answer({ accepted: true, until_at: work.set_aside_until });
      }
      if (action === "back_now") {
        work.set_aside_until = null;
        return answer({ accepted: true, until_at: null });
      }
      if (action === "stop_bringing") {
        if (!work.own_work)
          return refuse(refused("Only a card Atlas brought on its own takes this."));
        this.rules.push(`Stop bringing me cards like "${work.title}".`);
        return answer({ accepted: true, until_at: null });
      }
      // Its Open item's tracking, refused as atlas/api/card_attention.py refuses.
      const tracking = trackingAfter(action);
      if (tracking) {
        if (!work.tracking)
          return refuse(refused("This card follows no open item to pause or stop."));
        work.tracking = tracking;
        return answer({ accepted: true, until_at: null });
      }
      // Dismiss on a stuck card, or one whose work waits for the rep's answer or fix, stops that
      // work first; work waiting on its approval cards goes on (execution_attention.to_stop).
      const asks = work.task.status === "waiting" && work.task.wait_reason !== "approval";
      if (work.stuck_reason || asks) this.stopWork(task_id);
      this.dismissWork(task_id);
      answer({ accepted: true, until_at: null });
    },
    "trail.dismissed": (_params, { answer }) => answer({ cards: structuredClone(this.dismissed) }),
    "trail.dismiss_reason": ({ card, ids, reason }, { answer, refuse }) => {
      // Refused as atlas/api/card_attention.py refuses, in its words: for every card, or none.
      const works = new Set<string>();
      for (const id of ids) {
        const off =
          this.dismissed.some((each) => each.card === card && each.id === id) ||
          (card === "approval" && this.failedOff.has(id));
        if (!off) return refuse(refused("This card isn't dismissed, so it takes no reason."));
        const work =
          card === "atlas"
            ? this.engine.executions.get(id)
            : this.engine.executions.get(this.engine.cards.get(id)?.execution_id ?? "");
        if (!work?.own_work)
          return refuse(refused("Only a card Atlas brought on its own takes this."));
        works.add(work.title);
      }
      for (const id of ids) this.reasons.push({ card, id, reason });
      if (reason === "stop_bringing")
        for (const title of works) this.rules.push(`Stop bringing me cards like "${title}".`);
      answer({ accepted: true });
    },
    "trail.bring_back": ({ card, id }, { answer, refuse }) => {
      if (!this.bringsBack) return answer({ accepted: false, brought: "card" });
      // As the engine: work its Dismiss stopped holds nothing to show, so its Open item's check
      // runs instead and the card stays in history.
      const work = card === "atlas" ? this.engine.executions.get(id) : undefined;
      const stopped = !!work && work.task.status === "stopped" && !work.stuck_reason;
      const why = this.bringBack(card, id);
      if (why) return refuse(refused(why));
      if (stopped && work) work.dismissed = true;
      answer({ accepted: true, brought: stopped ? "check" : "card" });
    },
  };
}
