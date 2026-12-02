// The fake engine's Atlas mailboxes (atlas_mailbox.list): none until a test lists some; and a
// waiting Quote card's months for them (approval.quote_months), its mailbox and domain lines and
// the total priced again for those months, as the engine does (a mailbox each month, a domain
// each year they reach), the card still waiting and approval.update to every socket.
import type { AtlasMailbox, QuoteMonthsParams, SalesQuote } from "../../src/contract/generated";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";
import type { FakeStacklessEngine } from "./fake-stackless-engine";

const CENT = 10_000;

export class FakeAtlasMailboxes {
  /** What atlas_mailbox.list answers. */
  listed: AtlasMailbox[] = [];
  /** Every months change asked for, in order. */
  readonly months: QuoteMonthsParams[] = [];
  /** Set to refuse every months change with this reason. */
  refusal: string | null = null;

  constructor(private readonly engine: Pick<FakeStacklessEngine, "cards" | "publish">) {}

  readonly handlers: Pick<FakeEngine["handlers"], "atlas_mailbox.list" | "approval.quote_months"> =
    {
      "atlas_mailbox.list": (_params, { answer }) =>
        answer({ mailboxes: structuredClone(this.listed) }),
      "approval.quote_months": (params, { answer, refuse }) => {
        this.months.push(params);
        const card = this.engine.cards.get(params.approval_id);
        const refused =
          this.refusal ?? (card?.quote?.mailboxes ? null : "This quote buys no Atlas mailboxes.");
        if (refused || !card?.quote) {
          return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: refused ?? "" });
        }
        const changed = { ...card, quote: forMonths(card.quote, params.months) };
        this.engine.cards.set(card.id, structuredClone(changed));
        answer({ card: structuredClone(changed) });
        this.engine.publish(card.session_id, "approval.update", { card: structuredClone(changed) });
      },
    };
}

/** The quote with its Atlas mailboxes kept for `months`. */
function forMonths(quote: SalesQuote, months: number): SalesQuote {
  const lines = quote.lines.map((line) => {
    if (!line.per) return line;
    const periods = line.per === "month" ? months : Math.ceil(months / 12);
    return { ...line, most_cost_micro_usd: line.most * line.price_each_micro_usd * periods };
  });
  const maximum = lines.reduce((sum, line) => sum + line.most_cost_micro_usd, 0);
  const setAside = Math.ceil(maximum / CENT) * CENT;
  return {
    ...quote,
    lines,
    mailboxes: quote.mailboxes && { ...quote.mailboxes, months },
    maximum_micro_usd: maximum,
    set_aside_micro_usd: setAside,
    left_after_micro_usd: quote.balance_micro_usd - setAside,
  };
}
