// The fake engine's Quote cards (`sales.quote`): a Sales quote to find 25 people's work emails
// from the $1,000.00 testing grant, and the receipt the engine gives it once its task ends (15 of
// 25 found, 10 free, $0.02 charged, $0.01 back), as an approval.update says, once its work
// stopped (3 of 25, all returned), or once Atlas's lookups paused (2 of 25); and one to find
// companies, the people at them, their emails and US phones, with Research and writing free; one
// for a campaign Atlas runs from the rep's Gmail, with its sequence and footer; one buying 6 Atlas
// mailboxes on 3 domains for a month, and its receipt; one running a campaign from those 6 Atlas
// mailboxes, getting ready and then ready once paid; renewing those mailboxes, and its receipt;
// a campaign from the 4 Atlas mailboxes the rep already has; the reasons Pay is held back, the
// quote Change in words gives back, and a quote going stale.
import type { ApprovalCard, QuoteReceipt, SalesQuote } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

export const EMAILS_QUOTE: SalesQuote = {
  who: "The 25 people you listed",
  lines: [
    {
      step: "work_emails",
      what: "Find work emails",
      most: 25,
      per: null,
      price_each_micro_usd: 1_000,
      most_cost_micro_usd: 25_000,
    },
  ],
  sending: null,
  footer: null,
  mailboxes: null,
  renewing: null,
  mailboxes_ready: null,
  maximum_micro_usd: 25_000,
  set_aside_micro_usd: 30_000,
  balance_micro_usd: 1_000_000_000,
  left_after_micro_usd: 999_970_000,
  held_back: null,
  expires_at: Date.UTC(2026, 9, 10, 15, 0) / 1000,
  receipt: null,
};

const line = (
  step: SalesQuote["lines"][number]["step"],
  what: string,
  most: number,
  each: number,
) => ({
  step,
  what,
  most,
  per: null,
  price_each_micro_usd: each,
  most_cost_micro_usd: most * each,
});

export const PROSPECTING_QUOTE: SalesQuote = {
  ...EMAILS_QUOTE,
  who: "Heads of sales at US Series A fintechs",
  lines: [
    line("companies", "Find companies", 100, 1_000),
    line("people", "Find people", 200, 1_000),
    line("work_emails", "Find work emails", 200, 1_000),
    line("phones", "Find phones", 50, 1_000),
    line("research_and_writing", "Research and writing", 200, 0),
  ],
  maximum_micro_usd: 550_000,
  set_aside_micro_usd: 550_000,
  left_after_micro_usd: 999_450_000,
};

/** A campaign Atlas runs from the rep's own Gmail: 3 emails to each person over 2 weeks, every
 * one ending with the footer from their business address. */
export const CAMPAIGN_QUOTE: SalesQuote = {
  ...PROSPECTING_QUOTE,
  sending: {
    mailbox: "dana@acme.com",
    atlas_mailboxes: null,
    owned: false,
    emails: 3,
    over_days: 14,
  },
  footer:
    'Acme Inc · 1 Main St, Springfield, IL 62701\nNot interested? Reply "stop" and I won\'t email again.',
};

const DOLLAR = 1_000_000;

/** 6 Atlas mailboxes on 3 domains for a month, at the supplier's $10 a mailbox a month and $15 a
 * domain a year: up to $105.00. */
export const MAILBOX_QUOTE: SalesQuote = {
  ...EMAILS_QUOTE,
  who: "Your campaign's mailboxes",
  lines: [
    {
      step: "mailboxes",
      what: "Atlas mailboxes",
      most: 6,
      per: "month",
      price_each_micro_usd: 10 * DOLLAR,
      most_cost_micro_usd: 60 * DOLLAR,
    },
    {
      step: "domains",
      what: "Mailbox domains",
      most: 3,
      per: "year",
      price_each_micro_usd: 15 * DOLLAR,
      most_cost_micro_usd: 45 * DOLLAR,
    },
  ],
  mailboxes: { count: 6, months: 1 },
  maximum_micro_usd: 105 * DOLLAR,
  set_aside_micro_usd: 105 * DOLLAR,
  left_after_micro_usd: 895 * DOLLAR,
};

/** A campaign Atlas runs from the 6 Atlas mailboxes it buys: 3 emails to each person over 2
 * weeks, every one ending with the footer. */
export const MAILBOX_CAMPAIGN_QUOTE: SalesQuote = {
  ...MAILBOX_QUOTE,
  who: "Heads of sales at US Series A fintechs",
  sending: { mailbox: null, atlas_mailboxes: 6, owned: false, emails: 3, over_days: 14 },
  footer: CAMPAIGN_QUOTE.footer,
};

/** The mailbox quote's receipt: all 6 bought on their 3 domains, theirs until November 9, 2026. */
export const MAILBOX_RECEIPT: QuoteReceipt = {
  lines: [
    {
      step: "mailboxes",
      what: "Atlas mailboxes",
      quoted: 6,
      found: 6,
      not_found: 0,
      charged_micro_usd: 60 * DOLLAR,
    },
    {
      step: "domains",
      what: "Mailbox domains",
      quoted: 3,
      found: 3,
      not_found: 0,
      charged_micro_usd: 45 * DOLLAR,
    },
  ],
  charged_micro_usd: 105 * DOLLAR,
  returned_micro_usd: 0,
  balance_micro_usd: 895 * DOLLAR,
  stopped: false,
  paused: null,
  mailboxes_end_at: Date.UTC(2026, 10, 9, 15, 0) / 1000,
};

/** Renewing those 6 Atlas mailboxes, which end November 9, 2026, for a month more at $10 a month:
 * up to $60.00, theirs until December 9, 2026 once paid. */
export const RENEWAL_QUOTE: SalesQuote = {
  ...MAILBOX_QUOTE,
  who: "your 6 Atlas mailboxes",
  lines: MAILBOX_QUOTE.lines.slice(0, 1),
  renewing: {
    ends_at: Date.UTC(2026, 10, 9, 15, 0) / 1000,
    until: Date.UTC(2026, 11, 9, 15, 0) / 1000,
  },
  maximum_micro_usd: 60 * DOLLAR,
  set_aside_micro_usd: 60 * DOLLAR,
  left_after_micro_usd: 940 * DOLLAR,
  expires_at: Date.UTC(2026, 10, 9, 15, 0) / 1000,
};

/** The renewal's receipt: all 6 renewed, theirs until December 9, 2026. */
export const RENEWAL_RECEIPT: QuoteReceipt = {
  ...MAILBOX_RECEIPT,
  lines: MAILBOX_RECEIPT.lines.slice(0, 1),
  charged_micro_usd: 60 * DOLLAR,
  balance_micro_usd: 835 * DOLLAR,
  mailboxes_end_at: Date.UTC(2026, 11, 9, 15, 0) / 1000,
};

/** A campaign Atlas runs from the 4 Atlas mailboxes the rep already has, buying none. */
export const OWNED_CAMPAIGN_QUOTE: SalesQuote = {
  ...CAMPAIGN_QUOTE,
  sending: { mailbox: null, atlas_mailboxes: 4, owned: true, emails: 2, over_days: 4 },
};

export const QUOTE_CARD: ApprovalCard = {
  id: "quote-1",
  session_id: "session-1",
  kind: "sales.quote",
  account: "Atlas",
  summary: "Find work emails, up to 25",
  status: "pending",
  edited: false,
  problem: null,
  link: null,
  email: null,
  calendar: null,
  request: null,
  slack: null,
  note: null,
  text_message: null,
  crm: null,
  browser: null,
  finance: null,
  purchase: null,
  spend: null,
  app_action: null,
  app_launch: null,
  campaign: null,
  quote: EMAILS_QUOTE,
  proposed_at: Date.UTC(2026, 9, 9, 15, 0) / 1000,
  click_only: true,
  yes_word: "Pay and start",
  place: "approvals",
  category: "answer",
};

export const RECEIPT: QuoteReceipt = {
  lines: [
    {
      step: "work_emails",
      what: "Find work emails",
      quoted: 25,
      found: 15,
      not_found: 10,
      charged_micro_usd: 15_000,
    },
  ],
  charged_micro_usd: 20_000,
  returned_micro_usd: 10_000,
  balance_micro_usd: 999_980_000,
  stopped: false,
  paused: null,
  mailboxes_end_at: null,
};

/** The receipt of a quote whose work stopped (the rep's Stop) after 4 of the 25 lookups. */
export const STOPPED_RECEIPT: QuoteReceipt = {
  lines: [
    {
      step: "work_emails",
      what: "Find work emails",
      quoted: 25,
      found: 3,
      not_found: 1,
      charged_micro_usd: 3_000,
    },
  ],
  charged_micro_usd: 0,
  returned_micro_usd: 30_000,
  balance_micro_usd: 1_000_000_000,
  stopped: true,
  paused: null,
  mailboxes_end_at: null,
};

/** The receipt of a quote whose lookups paused after 2 of the 25: Atlas's data allowance was
 * used up, in the engine's words (atlas/approvals/blitz_share.py). */
export const PAUSED_RECEIPT: QuoteReceipt = {
  lines: [
    {
      step: "work_emails",
      what: "Find work emails",
      quoted: 25,
      found: 2,
      not_found: 0,
      charged_micro_usd: 2_000,
    },
  ],
  charged_micro_usd: 0,
  returned_micro_usd: 30_000,
  balance_micro_usd: 1_000_000_000,
  stopped: false,
  paused:
    "Atlas's lookups paused before the work finished: its data allowance was used up, so nothing more was charged.",
  mailboxes_end_at: null,
};

/** Why Pay is held back, as the engine words it (atlas/approvals/sales_quotes.py). */
export const HELD_BACK = {
  aDayOld:
    "This quote has gone stale: Atlas priced it more than a day ago. Ask Atlas for a fresh quote.",
  pricesChanged:
    "This quote has gone stale: Atlas's prices have changed since. Ask Atlas for a fresh quote.",
  moreThanTheBalance: "That's more than your Atlas balance of $1,000.00: ask Atlas for fewer.",
  noLongerCovered:
    "Your Atlas balance has gone down to $0.02 since this quote, so it no longer covers the $0.03 it sets aside: ask Atlas for fewer.",
};

/** The quote for 200 people Change in words gives back, priced afresh by the engine. */
export const TWO_HUNDRED_QUOTE: SalesQuote = {
  ...EMAILS_QUOTE,
  who: "200 heads of sales",
  lines: [line("work_emails", "Find work emails", 200, 1_000)],
  maximum_micro_usd: 200_000,
  set_aside_micro_usd: 200_000,
  left_after_micro_usd: 999_800_000,
};

/** The waiting quote has gone stale (or its balance moved): an approval.update holds Pay back
 * with `reason`, as the engine's recovery look publishes it. */
export function holdBack(engine: FakeEngine, id: string, reason: string): void {
  const card = engine.cards.get(id);
  if (!card?.quote) throw new Error(`no quote card ${id}`);
  card.quote.held_back = reason;
  engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
}

/** The quote is paid and its Atlas mailboxes bought: how many of them are `ready` to send yet, as
 * the engine's approval.update says (after Pay, then as its recovery look finds more ready). */
export function mailboxesReady(engine: FakeEngine, id: string, ready: number): void {
  const card = engine.cards.get(id);
  if (!card?.quote?.mailboxes) throw new Error(`no quote card buying mailboxes ${id}`);
  card.status = "sent";
  card.quote.mailboxes_ready = { ready, of: card.quote.mailboxes.count };
  engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
}

/** The paid quote's task ended: the card keeps its receipt, as an approval.update says. */
export function settleQuote(engine: FakeEngine, id: string, receipt: QuoteReceipt): void {
  const card = engine.cards.get(id);
  if (!card?.quote) throw new Error(`no quote card ${id}`);
  card.status = "sent";
  card.quote.receipt = receipt;
  engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
}
