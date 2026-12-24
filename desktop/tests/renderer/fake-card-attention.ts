// The fake engine's card attention (atlas/api/card_attention.py): Not now until 8am, Dismiss, Bring
// back.
import {
  RPC_ERROR_CODES,
  type ApprovalCard,
  type CardAttentionAction,
  type CardDismissReason,
  type DismissedCard,
  type ExecutionDisposition,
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
  /** What the user dismissed, newest first. */
  dismissed: DismissedCard[] = [];
  /** False: Bring back answers not accepted, the card left as it was. */
  bringsBack = true;
  /** Each reason the engine kept, in the order given. */
  reasons: { card: string; id: string; reason: CardDismissReason }[] = [];
  /** The Preferences Stop bringing these kept, by the heading of the work's card. */
  rules: string[] = [];
  /** The failed cards the user took off: they take a reason, and What Atlas did lists none. */
  readonly failedOff = new Set<string>();
  private readonly taken = new Map<string, string[]>();

  constructor(private readonly engine: FakeEngine) {}

  static aside(
    card: Pick<ApprovalCard, "lifecycle"> | { disposition: ExecutionDisposition },
  ): boolean {
    const until =
      "disposition" in card
        ? card.disposition.kind === "set_aside"
          ? card.disposition.until
          : null
        : card.lifecycle.status === "pending" || card.lifecycle.status === "failed"
          ? card.lifecycle.set_aside_until
          : null;
    return !!until && until > Date.now() / 1000;
  }

  /** `approval.decide {decision: "not_now"}`: the waiting card is set aside, still waiting. */
  notNow(card: ApprovalCard): ApprovalCard {
    if (card.lifecycle.status === "pending" || card.lifecycle.status === "failed") {
      card.lifecycle = { ...card.lifecycle, set_aside_until: nextMorning() };
    }
    this.changed(card);
    return structuredClone(card);
  }

  /** `approval.decide {decision: "back_now"}`: the card set aside waits again at once. */
  backNow(card: ApprovalCard): ApprovalCard {
    if (card.lifecycle.status === "pending" || card.lifecycle.status === "failed") {
      card.lifecycle = { ...card.lifecycle, set_aside_until: null };
    }
    this.changed(card);
    return structuredClone(card);
  }

  /** The morning came: every card set aside is back, and each approval card shown again. */
  morningCame(): void {
    for (const work of this.engine.executions.values()) {
      if (work.disposition.kind === "set_aside") work.disposition = { kind: "active" };
    }
    for (const card of this.engine.cards.values()) {
      if (
        (card.lifecycle.status !== "pending" && card.lifecycle.status !== "failed") ||
        !card.lifecycle.set_aside_until
      )
        continue;
      card.lifecycle = { ...card.lifecycle, set_aside_until: null };
      this.changed(card);
    }
  }

  /** The approval card was dismissed by the user: listed on its own, or (`withCard`) taken along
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
    Object.assign(work, { task, stuck: null, needs_you: false });
  }

  private dismissWork(id: string): void {
    const work = this.engine.executions.get(id);
    if (!work) return;
    work.disposition = { kind: "dismissed" };
    const finding = this.engine.discovery.findings?.find((f) => f.task_id === id);
    if (finding && finding.seen_at === null) finding.seen_at = Date.now() / 1000;
    this.record({ card: "atlas", id, heading: work.title });
    for (const review of work.reviews ?? []) {
      const card = this.engine.cards.get(review.id);
      if (card?.status !== "pending") continue;
      card.status = "dismissed";
      card.lifecycle = { status: "dismissed" };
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
    if (work) work.disposition = { kind: "active" };
    for (const card of this.taken.get(id) ?? []) this.waitingAgain(card);
    this.taken.delete(id);
    return null;
  }

  private waitingAgain(id: string): null {
    const card = this.engine.cards.get(id);
    if (card) {
      card.status = "pending";
      card.lifecycle = { status: "pending" };
      this.changed(card);
    }
    return null;
  }

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "execution.attention" | "trail.dismissed" | "trail.bring_back" | "trail.dismiss_reason"
  > = {
    "execution.attention": ({ task_id, action }, { answer, refuse }) => {
      const work = this.engine.executions.get(task_id);
      if (!work || !this.engine.tasks.has(task_id))
        return refuse(refused("This card is no longer kept."));
      if (action === "not_now") {
        const until = nextMorning();
        work.disposition = { kind: "set_aside", until };
        return answer({ accepted: true, until_at: until });
      }
      if (action === "back_now") {
        if (work.disposition.kind === "set_aside") work.disposition = { kind: "active" };
        return answer({ accepted: true, until_at: null });
      }
      if (action === "stop_bringing") {
        if (!work.own_work)
          return refuse(refused("Only a card Atlas brought on its own takes this."));
        this.rules.push(`Stop bringing me cards like "${work.title}".`);
        return answer({ accepted: true, until_at: null });
      }
      const tracking = trackingAfter(action);
      if (tracking) {
        if (!work.open_item?.tracking)
          return refuse(refused("This card follows no open item to pause or stop."));
        work.open_item = { ...work.open_item, tracking };
        return answer({ accepted: true, until_at: null });
      }
      const asks = work.task.status === "waiting" && work.task.wait_reason !== "approval";
      if (work.stuck || asks) this.stopWork(task_id);
      this.dismissWork(task_id);
      answer({ accepted: true, until_at: null });
    },
    "trail.dismissed": (_params, { answer }) => answer({ cards: structuredClone(this.dismissed) }),
    "trail.dismiss_reason": ({ card, ids, reason }, { answer, refuse }) => {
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
      const work = card === "atlas" ? this.engine.executions.get(id) : undefined;
      const stopped = !!work && work.task.status === "stopped" && !work.stuck;
      const why = this.bringBack(card, id);
      if (why) return refuse(refused(why));
      if (stopped && work) work.disposition = { kind: "dismissed" };
      answer({ accepted: true, brought: stopped ? "check" : "card" });
    },
  };
}
