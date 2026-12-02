// The fake engine's draft card menu, as the engine keeps it: approval.drafts_off (Grok's Send
// without a draft from now on) turns an email or Slack draft card's account's drafts off
// (`draft_mode` "send"), and approval.save_send_rule saves the card's `draft_rule` to Allow
// automatically as from a draft card (`draft_rule_saved`); either way the card still waits for the
// user's Send, and any other card is refused. Every socket hears the card. Each card the desktop
// asked about is kept, in order.
import {
  type ApprovalCard,
  type ApprovalSendRuleResult,
  RPC_ERROR_CODES,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export class FakeDraftModes {
  /** Each card the desktop turned drafts off from, in order. */
  readonly asked: string[] = [];
  /** Each card the desktop saved its rule from, in order. */
  readonly rulesSaved: string[] = [];
  /** Each card the desktop asked the rule of for typed recipients, in order. */
  readonly rulesAsked: string[] = [];

  /** The rule Allow these recipients saves for `card` sent with `edits`, as the engine words it
   * (`draft_mode.send_rule`): an email's for exactly who it reaches, else the card's own; with
   * none, why not (`draft_mode.why_no_send_rule`). */
  ruleFor(
    card: ApprovalCard,
    edits: Partial<Record<"to" | "cc" | "bcc", string[] | null>>,
  ): ApprovalSendRuleResult {
    if (card.draft_mode !== "draft" || !card.draft_rule) return { rule: null };
    const email = card.email;
    if (!email) return { rule: card.draft_rule };
    const reached = (["to", "cc", "bcc"] as const).flatMap((field) => edits[field] ?? email[field]);
    if (reached.length === 0) return { rule: null, why_not: "no one to name" };
    if (reached.length > 10) return { rule: null, why_not: "more than 10 people" };
    const people =
      reached.length === 1
        ? reached[0]
        : `${reached.slice(0, -1).join(", ")} and ${reached.at(-1) ?? ""}`;
    return { rule: `Send emails from ${card.account} to ${people} without a draft card` };
  }

  constructor(private readonly engine: FakeEngine) {}

  readonly handlers: Pick<
    FakeEngine["handlers"],
    "approval.drafts_off" | "approval.save_send_rule" | "approval.send_rule"
  > = {
    // As the engine words it for the recipients typed on the card; every one asked is kept.
    "approval.send_rule": ({ approval_id, edits }, { answer, refuse }) => {
      this.rulesAsked.push(approval_id);
      const card = this.engine.cards.get(approval_id);
      if (!card)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `No approval card '${approval_id}'.`,
        });
      answer(this.ruleFor(card, edits ?? {}));
    },
    "approval.drafts_off": ({ approval_id }, { answer, refuse }) => {
      this.asked.push(approval_id);
      const card = this.engine.cards.get(approval_id);
      if (!card || card.draft_mode == null)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Only an email or Slack draft card can turn its account's drafts off.",
        });
      card.draft_mode = "send";
      this.answered(card, answer);
    },
    "approval.save_send_rule": ({ approval_id }, { answer, refuse }) => {
      this.rulesSaved.push(approval_id);
      const card = this.engine.cards.get(approval_id);
      const rule = card?.draft_rule;
      if (!card || !rule)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Only an email or Slack draft card can save a rule for its recipients.",
        });
      const saved = this.engine.autoReview.rules.some(
        (each) => each.text === rule && each.kind === "allow_automatically",
      );
      if (!saved) this.engine.autoReview.seed(rule, "allow_automatically", "draft_card");
      card.draft_rule_saved = true;
      this.answered(card, answer);
    },
  };

  private answered(card: ApprovalCard, answer: (result: { card: ApprovalCard }) => void) {
    answer({ card: structuredClone(card) });
    this.engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
  }
}
