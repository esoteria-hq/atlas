// What became of a card from an engine older than `ApprovalCard.outcome`, worked out from its
// status, its flags and the engine's words the way this app did before the engine decided it.
// The desktop and the server release separately and either may go first, a server can be rolled
// back to the release before, and nothing holds a new app back from an older server
// (docs/specs/2026-10-10-desktop-updates-and-releases.md, Independent server compatibility: the
// floor is only on the desktop's version), so a card may come with no outcome. Remove this module,
// and its reading of `problem`, once no server Atlas supports sends a card without one
// (.scratch/card-kinds/issues/04-the-desktop-draws-the-outcome.md).
import {
  type ApprovalCard,
  type CardOutcome,
  type CardOutcomeState,
  type EmailDraft,
  HELD_ACTIONS,
  type MacAppUse,
  type SalesQuote,
  type SlackDestination,
  type YesForms,
} from "../../../contract/generated";
import { afterItsYes, notThrough, underWay, wentThrough } from "../../../shared/yes-word";
import { kindsWhere } from "./kind-facts";
import { ruleAfterSend } from "./rule-after-send";

/** The card's fields its outcome is worked out from. */
export type OlderCard = Pick<ApprovalCard, "kind" | "status" | "summary" | "yes_word"> &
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
    >
  > & {
    email?: Pick<EmailDraft, "to"> | null;
    slack?: { destination: Pick<SlackDestination, "kind"> } | null;
    mac_app?: Pick<MacAppUse, "app"> | null;
  };

/** `card`'s outcome as the engine before `outcome` would have had it read. A rate limit is the
 * only reason it gives: the other reasons were only ever in the engine's words. */
export function olderEngineOutcome(card: OlderCard): CardOutcome {
  const pressed = OWN_YES[card.kind] ?? card.yes_word;
  const yes = {
    under_way: underWay(pressed),
    went: wentThrough(pressed),
    not_went: HELD.has(card.kind) && !(card.kind in OWN_YES) ? "Failed" : notThrough(pressed),
  };
  const limited = card.status === "sending" ? card.rate_limited : null;
  return {
    ...lineOf(card, yes),
    yes,
    reason: limited ? { kind: "rate_limited", ...limited } : null,
  };
}

/** The cards whose yes sends a message to someone: one that went names who it reached. */
const SENDS = kindsWhere((facts) => facts.messagesSomeone);

/** The cards holding one action Atlas wants to take, as the engine lists them. */
const HELD: ReadonlySet<ApprovalCard["kind"]> = new Set(HELD_ACTIONS);

/** The held actions a provider takes on, a launch, and their kind's own yes, which they read in
 * place of the Allow they show: the model hears the provider accepted them, so the user sees them
 * launch, as the engine now says (.scratch/card-kinds/issues/06-the-disagreements-decided.md). */
const OWN_YES: Partial<Record<ApprovalCard["kind"], string>> = {
  "instantly.send": "Launch",
  "app.launch": "Launch",
};

type Line = Omit<CardOutcome, "yes" | "reason">;

const at = (
  state: CardOutcomeState,
  word: string | null,
  why: string | null = null,
  detail: string | null = null,
): Line => ({ state, word, why, detail });

function lineOf(card: OlderCard, yes: YesForms): Line {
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
  // The engine's own words for what it is doing (a save to the mailbox's Drafts) never claim a send.
  if (status === "sending")
    return at("working", problem ? "Working…" : `${yes.under_way}…`, problem);
  if (status === "unknown")
    return at(
      "cant_tell",
      "Couldn't confirm",
      problem || "Check whether it went through before trying again.",
    );
  if (status === "sent" && card.quote && quoteGoing(card.quote))
    return at("working", card.quote.receipt ? "Getting ready…" : "Working…");
  if (status === "failed")
    return at(
      "failed",
      yes.not_went,
      problem,
      card.stuck ? null : said(problem, ruleAfterSend(card)),
    );
  if (status === "sent") return wentLine(card, yes);
  return closedLine(card);
}

/** What a held card's Always allow kept, as its settled line says it: an Auto Review card's rule,
 * else the account's action on Connectors. */
function alwaysKept(card: OlderCard): string {
  if (card.kind === "auto_review.action") return "Added to your Allow rules";
  return "Set to Always allow in Connectors";
}

function wentLine(card: OlderCard, yes: YesForms): Line {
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
  if (SENDS.has(card.kind))
    return at(
      "went",
      yes.went,
      null,
      said(card.email?.to.join(", ") || card.summary, ruleAfterSend(card)),
    );
  return at("went", yes.went, null, afterItsYes(card.summary, card.yes_word));
}

/** A dismissed card: the user said no, Atlas withdrew it, or it was saved to Drafts, read from
 * the engine's words for it. */
function closedLine(card: OlderCard): Line {
  const app = card.mac_app?.app;
  if (app && card.decided_by) return at("denied", "Not allowed", null, `Atlas won't use ${app}`);
  const problem = card.problem ?? "";
  const expired = EXPIRED.find(([words]) => problem.includes(words));
  if (expired) return at("expired", "Expired", null, expired[1]);
  if (problem.includes("new message"))
    return at("cancelled", "Cancelled by your new message", null, card.summary);
  if (problem.startsWith("Saved to "))
    return at("saved", "Saved", null, problem.replace(/^Saved to /, "In "));
  if (card.decided_by)
    return HELD.has(card.kind)
      ? at("denied", "Denied", null, "Atlas won't do this")
      : at("dismissed", "Dismissed", null, card.summary);
  return at("withdrawn", "Withdrawn", null, problem || card.summary);
}

/** The older engine's words for a card nobody answered in time, and what its line says of them. */
const EXPIRED: readonly (readonly [string, string])[] = [
  ["expired before anyone answered", "No answer in 30 minutes, so Atlas didn't do this"],
  ["went unanswered, so nothing ran", "No answer in 10 minutes, so nothing ran"],
];

/** A settled line's detail: its parts that say something, " · " between them. */
const said = (...parts: (string | null | undefined)[]): string | null =>
  parts.filter(Boolean).join(" · ") || null;

/** A paid quote's work still going: no receipt yet, or the mailboxes it bought still getting
 * ready. */
const quoteGoing = ({ receipt, mailboxes_ready: ready }: SalesQuote): boolean =>
  !receipt || (!!ready && ready.ready < ready.of);
