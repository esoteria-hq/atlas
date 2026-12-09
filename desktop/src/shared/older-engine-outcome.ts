// What became of a card from an engine older than `ApprovalCard.outcome`, worked out here.
// A server may be older than the app (docs/specs/2026-10-10-desktop-updates-and-releases.md).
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
} from "../contract/generated";
import { kindsWhere } from "./card-kind-facts";
import { ruleAfterSend } from "./rule-after-send";
import { afterItsYes, notThrough, underWay, wentThrough } from "./yes-word";

type OlderBody =
  | { kind: "email.send"; email: Pick<EmailDraft, "to"> }
  | { kind: "slack.send"; slack: { destination: Pick<SlackDestination, "kind"> } }
  | { kind: "mac_app.use"; mac_app: Pick<MacAppUse, "app"> }
  | { kind: "sales.quote"; quote?: SalesQuote | null }
  | {
      kind: Exclude<
        ApprovalCard["body"]["kind"],
        "email.send" | "slack.send" | "mac_app.use" | "sales.quote"
      >;
    };

type OlderCard = Pick<ApprovalCard, "kind" | "status" | "summary" | "yes_word"> &
  Partial<
    Pick<
      ApprovalCard,
      | "problem"
      | "decided_by"
      | "rate_limited"
      | "checking"
      | "stuck"
      | "provider_accepted"
      | "always_allowed"
      | "always_allow"
      | "allowed_recipient_outcome"
      | "draft_rule_outcome"
    >
  > & {
    body?: OlderBody | null;
  };

/** A rate limit is the only reason it gives; the others were only ever in the engine's words. */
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

const SENDS = kindsWhere((facts) => facts.messagesSomeone);

const HELD: ReadonlySet<ApprovalCard["kind"]> = new Set(HELD_ACTIONS);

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
  if (status === "sending")
    return at("working", problem ? "Working…" : `${yes.under_way}…`, problem);
  if (status === "unknown")
    return at(
      "cant_tell",
      "Couldn't confirm",
      problem || "Check whether it went through before trying again.",
    );
  if (
    status === "sent" &&
    card.body?.kind === "sales.quote" &&
    card.body.quote &&
    quoteGoing(card.body.quote)
  )
    return at("working", card.body.quote.receipt ? "Getting ready…" : "Working…");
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

function alwaysKept(card: OlderCard): string {
  if (card.kind === "auto_review.action") return "Added to your Allow rules";
  return "Set to Always allow in Connectors";
}

function wentLine(card: OlderCard, yes: YesForms): Line {
  const accepted = card.provider_accepted
    ? `${card.provider_accepted} accepted it · delivery not yet verified`
    : null;
  const app = card.body?.kind === "mac_app.use" ? card.body.mac_app.app : undefined;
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
      said(
        (card.body?.kind === "email.send" ? card.body.email.to.join(", ") : "") || card.summary,
        ruleAfterSend(card),
      ),
    );
  return at("went", yes.went, null, afterItsYes(card.summary, card.yes_word));
}

function closedLine(card: OlderCard): Line {
  const app = card.body?.kind === "mac_app.use" ? card.body.mac_app.app : undefined;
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

const EXPIRED: readonly (readonly [string, string])[] = [
  ["expired before anyone answered", "No answer in 30 minutes, so Atlas didn't do this"],
  ["went unanswered, so nothing ran", "No answer in 10 minutes, so nothing ran"],
];

const said = (...parts: (string | null | undefined)[]): string | null =>
  parts.filter(Boolean).join(" · ") || null;

const quoteGoing = ({ receipt, mailboxes_ready: ready }: SalesQuote): boolean =>
  !receipt || (!!ready && ready.ready < ready.of);
