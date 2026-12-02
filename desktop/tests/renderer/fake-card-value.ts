// The fake engine's approval.value, as the engine keeps the rep's own figure for a card: it
// replaces Atlas's (by "rep", "You said"), on Atlas's deal and book when the rep names no book,
// a null amount brings Atlas's back, a spend or a purchase is refused, and so is a figure with no
// currency on a card with no figure, asking which; every socket hears the
// card. Each figure the desktop sent is kept in `said`.
import {
  type ApprovalValueParams,
  RPC_ERROR_CODES,
  type Worth,
} from "../../src/contract/generated";
import type { FakeEngine } from "./fake-engine";

const SYMBOLS: Record<string, string> = { USD: "$", EUR: "€", GBP: "£" };

export class FakeCardValues {
  /** Every figure the desktop sent, in order. */
  readonly said: ApprovalValueParams[] = [];
  /** Atlas's own figure behind each card the rep gave one, to bring back; a test whose card
   * starts with the rep's figure sets Atlas's here. */
  readonly atlas = new Map<string, Worth | null>();

  constructor(private readonly engine: FakeEngine) {}

  readonly handlers: Pick<FakeEngine["handlers"], "approval.value"> = {
    "approval.value": (params, { answer, refuse }) => {
      this.said.push(structuredClone(params));
      const card = this.engine.cards.get(params.approval_id);
      if (!card)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `No approval card '${params.approval_id}'.`,
        });
      if (card.kind === "credits.spend" || card.kind === "finance.buy")
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "A spend or a purchase has no worth to set.",
        });
      if (!this.atlas.has(card.id))
        this.atlas.set(card.id, card.value?.by === "atlas" ? card.value : null);
      const atlas = this.atlas.get(card.id) ?? null;
      if (params.amount_cents !== null && !params.currency && !atlas && !card.value)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message:
            "Which currency is that in? Say it with the figure, such as “30k euros” or “30k US dollars”.",
        });
      card.value = params.amount_cents === null ? atlas : yours(params, atlas);
      answer({ card: structuredClone(card) });
      this.engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
    },
  };
}

function yours(params: ApprovalValueParams, atlas: Worth | null): Worth {
  const cents = params.amount_cents ?? 0;
  const currency = (params.currency ?? atlas?.currency ?? "USD").toUpperCase();
  const whole = Math.round(cents / 100).toLocaleString("en-US");
  const symbol = SYMBOLS[currency];
  return {
    deal_id: atlas?.deal_id ?? null,
    amount_cents: cents,
    currency,
    book: params.book ?? atlas?.book ?? "grow",
    basis: atlas?.basis ?? "your figure",
    how: `You said it's worth ${symbol ? `${symbol}${whole}` : `${whole} ${currency}`}`,
    source: "You said",
    by: "rep",
  };
}
