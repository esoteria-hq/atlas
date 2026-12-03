// What became of a card, as the fake engine decides it for every card it sends
// (`ApprovalCard.outcome`): the engine's `store/card_outcomes` and `api/outcome_views`, from the
// card and what the engine kept of it besides (`Kept`). The engine's examples
// (tests/api/card_outcome_examples.json, written by scripts/card_outcome_examples.py) hold it to
// the engine's answers for every kind and state (`card-outcome-examples.test.ts`).
import {
  type ApprovalCard,
  type CardOutcome,
  type CardOutcomeReason,
  type CardOutcomeState,
  type EmailDraft,
  HELD_ACTIONS,
  type MacAppUse,
  type SlackDestination,
  type YesForms,
} from "../../src/contract/generated";
import { kindsWhere } from "../../src/renderer/app/approvals/kind-facts";
import { afterItsYes, notThrough, underWay, wentThrough } from "../../src/shared/yes-word";

/** What the engine keeps of a card besides the card: an email it saved to a mailbox's Drafts
 * (the mailbox, null for a save that named none), why Atlas withdrew it, and how far a website
 * card the user chose to send themselves got (`card_outcomes.SentYourself`). */
export interface Kept {
  drafts: { mailbox: string | null } | null;
  ending:
    | { kind: "expired"; waited: number | null }
    | { kind: "new_message" }
    | { kind: "sent_yourself"; stage: keyof typeof SENT_YOURSELF }
    | null;
}

/** Each stage of a card the user sends themselves: where it leaves the card, its pill's word and
 * the line under its title (`card_outcomes._SENT_YOURSELF`, `outcome_views._SENT_YOURSELF`). */
const SENT_YOURSELF = {
  holding: ["working", "You're sending it", "Press Hand back on the Screen when you're done."],
  done: ["handed_back", "Handed back", "Atlas checks whether it went and tells you here."],
  skipped: ["dismissed", "Skipped", "You skipped it, so it may not have gone."],
  closed: ["dismissed", "Screen closed", "You closed the Screen without handing back."],
  unknown: ["dismissed", "Left to you", null],
} as const satisfies Record<string, readonly [CardOutcomeState, string, string | null]>;

export const NOTHING_KEPT: Kept = { drafts: null, ending: null };

/** The card's fields its outcome reads; an example carries only these. */
export type OutcomeCard = Pick<ApprovalCard, "kind" | "status" | "summary" | "yes_word"> &
  Partial<
    Pick<
      ApprovalCard,
      | "problem"
      | "decided_by"
      | "rate_limited"
      | "checking"
      | "quote"
      | "stuck"
      | "provider_accepted"
      | "always_allowed"
      | "always_allow"
      | "allowed_recipient_outcome"
      | "draft_rule_outcome"
      | "stopped_on"
    >
  > & {
    email?: Pick<EmailDraft, "to"> | null;
    slack?: { destination: Pick<SlackDestination, "kind"> } | null;
    mac_app?: Pick<MacAppUse, "app"> | null;
  };

/** `card`'s outcome, as the engine decides it from the card and what it kept. */
export function engineOutcome(card: OutcomeCard, kept: Kept = NOTHING_KEPT): CardOutcome {
  const pressed = OWN_YES[card.kind] ?? card.yes_word;
  const yes = {
    under_way: underWay(pressed),
    went: wentThrough(pressed),
    not_went: HELD.has(card.kind) && !(card.kind in OWN_YES) ? "Failed" : notThrough(pressed),
  };
  const limited = card.status === "sending" ? card.rate_limited : null;
  return {
    ...lineOf(card, kept, yes),
    yes,
    reason: limited ? { kind: "rate_limited", ...limited } : reasonOf(card, kept),
  };
}

/** The engine's facts the outcome reads: an email, a Slack message, a text or a website's page
 * messages someone (`messages_someone`); the held actions are `HELD_ACTIONS`. */
const MESSAGES = kindsWhere((facts) => facts.messagesSomeone);
const HELD: ReadonlySet<ApprovalCard["kind"]> = new Set(HELD_ACTIONS);

/** The held actions a provider takes on (`handed_on`), a launch, and their kind's own yes, which
 * their outcome says in place of the Allow they show (`outcome_views._pressed`). */
const OWN_YES: Partial<Record<ApprovalCard["kind"], string>> = {
  "instantly.send": "Launch",
  "app.launch": "Launch",
};

/** Where the stored card stands (`card_outcomes.card_outcome`). */
function stored(card: OutcomeCard, kept: Kept): CardOutcomeState {
  if (card.status === "dismissed") {
    if (kept.drafts) return "saved";
    if (kept.ending?.kind === "sent_yourself") return SENT_YOURSELF[kept.ending.stage][0];
    if (card.decided_by) return HELD.has(card.kind) ? "denied" : "dismissed";
    if (kept.ending) return kept.ending.kind === "expired" ? "expired" : "cancelled";
    return "withdrawn";
  }
  const BY_STATUS = {
    pending: "waiting",
    sending: "working",
    sent: "went",
    failed: "failed",
    unknown: "cant_tell",
  } as const;
  return BY_STATUS[card.status];
}

function reasonOf(card: OutcomeCard, kept: Kept): CardOutcomeReason | null {
  if (kept.drafts)
    return card.status === "dismissed"
      ? { kind: "saved_to_drafts", mailbox: kept.drafts.mailbox ?? "Gmail" }
      : { kind: "saving_to_drafts" };
  if (card.status !== "dismissed" || card.decided_by || kept.ending?.kind === "sent_yourself")
    return null;
  return kept.ending;
}

type Line = Omit<CardOutcome, "yes" | "reason">;

const at = (
  state: CardOutcomeState,
  word: string | null,
  why: string | null = null,
  detail: string | null = null,
): Line => ({ state, word, why, detail });

function lineOf(card: OutcomeCard, kept: Kept, yes: YesForms): Line {
  const { status } = card;
  const problem = card.problem ?? null;
  if (status === "pending") return at("waiting", null);
  if (status === "sending" && card.rate_limited)
    return at("working", null, `${card.rate_limited.provider} is rate limiting.`);
  if (card.checking)
    return at(
      "working",
      "Checking…",
      status === "sending"
        ? "Atlas is checking whether the last try went through before it tries again."
        : "Atlas is checking whether it went through.",
    );
  if (status === "sending")
    return at("working", problem ? "Working…" : `${yes.under_way}…`, problem);
  if (status === "unknown")
    return at(
      "cant_tell",
      "Couldn't confirm",
      problem || "Check whether it went through before trying again.",
    );
  const quote = card.quote;
  if (status === "sent" && quote) {
    const ready = quote.mailboxes_ready;
    if (!quote.receipt || (ready && ready.ready < ready.of))
      return at("working", quote.receipt ? "Getting ready…" : "Working…");
  }
  if (status === "failed")
    return at(
      "failed",
      yes.not_went,
      card.stopped_on ?? problem,
      card.stuck ? null : parts(problem, afterSend(card)),
    );
  if (status === "sent") return wentLine(card, yes);
  return closedLine(card, kept, problem);
}

/** What a held card's Always allow kept, as its settled line says it: an Auto Review card's rule,
 * else the account's action on Connectors. */
function alwaysKept(card: OutcomeCard): string {
  if (card.kind === "auto_review.action") return "Added to your Allow rules";
  return "Set to Always allow in Connectors";
}

function wentLine(card: OutcomeCard, yes: YesForms): Line {
  const accepted = card.provider_accepted
    ? `${card.provider_accepted} accepted it · delivery not yet verified`
    : null;
  const app = card.mac_app?.app;
  if (app && card.always_allowed)
    return at("went", "Always allowed", accepted, `Turn ${app} off in Settings`);
  if (app) return at("went", "Allowed", accepted, `${app} for this request`);
  if (accepted) return at("went", "Sent", accepted, accepted);
  const held = HELD.has(card.kind);
  if (held && card.always_allowed) return at("went", "Always allowed", null, alwaysKept(card));
  if (held && card.kind in OWN_YES) return at("went", yes.went, null, card.summary);
  if (held) return at("went", card.always_allow ? "Allowed once" : "Allowed", null, card.summary);
  if (MESSAGES.has(card.kind)) {
    const to = card.email?.to.join(", ") ?? "";
    return at("went", yes.went, null, parts(to || card.summary, afterSend(card)));
  }
  return at("went", yes.went, null, afterItsYes(card.summary, card.yes_word));
}

/** A dismissed card: the user said no, Atlas withdrew it, it was saved to Drafts, or the user
 * chose to send it themselves. */
function closedLine(card: OutcomeCard, kept: Kept, problem: string | null): Line {
  const app = card.mac_app?.app;
  if (app && card.decided_by) return at("denied", "Not allowed", null, `Atlas won't use ${app}`);
  if (kept.ending?.kind === "sent_yourself") {
    const [state, word, why] = SENT_YOURSELF[kept.ending.stage];
    return at(state, word, why, card.summary);
  }
  switch (stored(card, kept)) {
    case "expired": {
      const waited = kept.ending?.kind === "expired" ? kept.ending.waited : null;
      return at("expired", "Expired", null, (waited !== null && EXPIRED.get(waited)) || IN_TIME);
    }
    case "cancelled":
      return at("cancelled", "Cancelled by your new message", null, card.summary);
    case "saved":
      return at("saved", "Saved", null, `In your ${kept.drafts?.mailbox ?? "Gmail"} Drafts.`);
    case "denied":
      return at("denied", "Denied", null, "Atlas won't do this");
    case "dismissed":
      return at("dismissed", "Dismissed", null, card.summary);
    default:
      return at("withdrawn", "Withdrawn", null, problem || card.summary);
  }
}

const EXPIRED = new Map([
  [600, "No answer in 10 minutes, so nothing ran"],
  [1800, "No answer in 30 minutes, so Atlas didn't do this"],
]);
const IN_TIME = "No answer in time, so Atlas didn't do this";

function afterSend(card: OutcomeCard): string | null {
  const person = card.allowed_recipient_outcome;
  if (person && person !== "on_send")
    return person === "added"
      ? "Added to your allowed recipients"
      : "Not added to your allowed recipients, as it didn't send";
  const rule = card.draft_rule_outcome;
  if (!rule || rule === "on_send") return null;
  return {
    added: "Added to your Allow rules",
    not_sent: "Not added to your Allow rules, as it didn't send",
    not_saved: "Not added: your Allow rules are full",
  }[rule];
}

const parts = (...said: (string | null)[]): string | null =>
  said.filter(Boolean).join(" · ") || null;
