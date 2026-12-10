// What became of a card, as the fake engine decides it for every card it sends
// (`ApprovalCard.outcome`).
// The engine's examples (tests/api/card_outcome_examples.json) hold it to the engine's answers
// (`card-outcome-examples.test.ts`).
import {
  type ApprovalCard,
  type CardOutcome,
  type CardOutcomeReason,
  type CardOutcomeState,
  type DismissedLifecycle,
  type EmailDraft,
  HELD_ACTIONS,
  type MacAppUse,
  type SentLifecycle,
  type SlackDestination,
  type YesForms,
} from "../../src/contract/generated";
import { kindsWhere } from "../../src/shared/card-kind-facts";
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

const SENT_YOURSELF = {
  holding: ["working", "You're sending it", "Press Hand back on the Screen when you're done."],
  done: ["handed_back", "Handed back", "Atlas checks whether it went and tells you here."],
  skipped: ["dismissed", "Skipped", "You skipped it, so it may not have gone."],
  closed: ["dismissed", "Screen closed", "You closed the Screen without handing back."],
  unknown: ["dismissed", "Left to you", null],
} as const satisfies Record<string, readonly [CardOutcomeState, string, string | null]>;

export const NOTHING_KEPT: Kept = { drafts: null, ending: null };

type OutcomeBody =
  | { kind: "email.send"; email: Pick<EmailDraft, "to"> }
  | { kind: "slack.send"; slack: { destination: Pick<SlackDestination, "kind"> } }
  | { kind: "mac_app.use"; mac_app: Pick<MacAppUse, "app"> }
  | {
      kind: "sales.quote";
      quote?: import("../../src/contract/generated").SalesQuote | null;
    }
  | {
      kind: Exclude<
        ApprovalCard["body"]["kind"],
        "email.send" | "slack.send" | "mac_app.use" | "sales.quote"
      >;
    };

/** The card's fields its outcome reads; an example carries only these. */
export type OutcomeCard = Pick<
  ApprovalCard,
  "kind" | "status" | "lifecycle" | "summary" | "yes_word"
> &
  Partial<
    Pick<ApprovalCard, "always_allow" | "allowed_recipient_outcome" | "draft_rule_outcome">
  > & {
    body?: OutcomeBody | null;
  };

/** `card`'s outcome, as the engine decides it from the card and what it kept. */
export function engineOutcome(card: OutcomeCard, kept: Kept = NOTHING_KEPT): CardOutcome {
  const pressed = OWN_YES[card.kind] ?? card.yes_word;
  const yes = {
    under_way: underWay(pressed),
    went: wentThrough(pressed),
    not_went: HELD.has(card.kind) && !(card.kind in OWN_YES) ? "Failed" : notThrough(pressed),
  };
  const limited =
    card.lifecycle.status === "sending" ? (card.lifecycle.rate_limited ?? null) : null;
  return {
    ...lineOf(card, kept, yes),
    yes,
    reason: limited ? { kind: "rate_limited", ...limited } : reasonOf(card, kept),
  };
}

const MESSAGES = kindsWhere((facts) => facts.messagesSomeone);
const HELD: ReadonlySet<ApprovalCard["kind"]> = new Set(HELD_ACTIONS);

const OWN_YES: Partial<Record<ApprovalCard["kind"], string>> = {
  "instantly.send": "Launch",
  "app.launch": "Launch",
};

function stored(card: OutcomeCard, kept: Kept): CardOutcomeState {
  const { lifecycle } = card;
  if (lifecycle.status === "dismissed") {
    if (kept.drafts) return "saved";
    if (kept.ending?.kind === "sent_yourself") return SENT_YOURSELF[kept.ending.stage][0];
    if (lifecycle.decided_by) return HELD.has(card.kind) ? "denied" : "dismissed";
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
  return BY_STATUS[lifecycle.status];
}

function reasonOf(card: OutcomeCard, kept: Kept): CardOutcomeReason | null {
  const { lifecycle } = card;
  if (kept.drafts)
    return lifecycle.status === "dismissed"
      ? { kind: "saved_to_drafts", mailbox: kept.drafts.mailbox ?? "Gmail" }
      : { kind: "saving_to_drafts" };
  if (
    lifecycle.status !== "dismissed" ||
    lifecycle.decided_by ||
    kept.ending?.kind === "sent_yourself"
  )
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
  const { lifecycle } = card;
  switch (lifecycle.status) {
    case "pending":
      return at("waiting", null);
    case "sending": {
      if (lifecycle.rate_limited)
        return at("working", null, `${lifecycle.rate_limited.provider} is rate limiting.`);
      if (lifecycle.checking)
        return at(
          "working",
          "Checking…",
          "Atlas is checking whether the last try went through before it tries again.",
        );
      const problem = lifecycle.problem ?? null;
      return at("working", problem ? "Working…" : `${yes.under_way}…`, problem);
    }
    case "unknown": {
      if (lifecycle.checking)
        return at("working", "Checking…", "Atlas is checking whether it went through.");
      const problem = lifecycle.problem ?? null;
      return at(
        "cant_tell",
        "Couldn't confirm",
        problem || "Check whether it went through before trying again.",
      );
    }
    case "sent": {
      const quote = card.body?.kind === "sales.quote" ? card.body.quote : null;
      if (quote) {
        const ready = quote.mailboxes_ready;
        if (!quote.receipt || (ready && ready.ready < ready.of))
          return at("working", quote.receipt ? "Getting ready…" : "Working…");
      }
      return wentLine(card, lifecycle, yes);
    }
    case "failed": {
      const problem = lifecycle.problem ?? null;
      return at(
        "failed",
        yes.not_went,
        lifecycle.stopped_on ?? problem,
        lifecycle.stuck ? null : parts(problem, afterSend(card)),
      );
    }
    case "dismissed":
      return closedLine(card, lifecycle, kept);
  }
}

function alwaysKept(card: OutcomeCard): string {
  if (card.kind === "auto_review.action") return "Added to your Allow rules";
  return "Set to Always allow in Connectors";
}

function wentLine(card: OutcomeCard, sent: SentLifecycle, yes: YesForms): Line {
  const accepted = sent.provider_accepted
    ? `${sent.provider_accepted} accepted it · delivery not yet verified`
    : null;
  const app = card.body?.kind === "mac_app.use" ? card.body.mac_app.app : undefined;
  if (app && sent.always_allowed)
    return at("went", "Always allowed", accepted, `Turn ${app} off in Settings`);
  if (app) return at("went", "Allowed", accepted, `${app} for this request`);
  if (accepted) return at("went", "Sent", accepted, accepted);
  const held = HELD.has(card.kind);
  if (held && sent.always_allowed) return at("went", "Always allowed", null, alwaysKept(card));
  if (held && card.kind in OWN_YES) return at("went", yes.went, null, card.summary);
  if (held) return at("went", card.always_allow ? "Allowed once" : "Allowed", null, card.summary);
  if (MESSAGES.has(card.kind)) {
    const to = card.body?.kind === "email.send" ? card.body.email.to.join(", ") : "";
    return at("went", yes.went, null, parts(to || card.summary, afterSend(card)));
  }
  return at("went", yes.went, null, afterItsYes(card.summary, card.yes_word));
}

function closedLine(card: OutcomeCard, dismissed: DismissedLifecycle, kept: Kept): Line {
  const app = card.body?.kind === "mac_app.use" ? card.body.mac_app.app : undefined;
  if (app && dismissed.decided_by)
    return at("denied", "Not allowed", null, `Atlas won't use ${app}`);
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
      return at("withdrawn", "Withdrawn", null, dismissed.problem || card.summary);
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
