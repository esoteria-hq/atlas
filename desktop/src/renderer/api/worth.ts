// What a card's money is worth as the app shows it; Home's totals come from financial.summary.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type {
  ApprovalCard,
  FinancialSummary,
  Worth as WireWorth,
  WorthEstimate,
} from "../../contract/generated";
import type { Book } from "../components/book-mark";
import { byCurrency, figureList, money, preciseMoney } from "../../shared/money";
import { useWorthApi } from "./engine-worth";
import type { WorkArea } from "./financial";
import { followed } from "./followed-pages";

/** Who supplied the figure: the user ("You said"), Atlas's own estimate (never summed), or a
 * Rolodex deal (deduplicated by deal id). */
type CardWorthBy =
  { kind: "user"; deal?: string } | { kind: "estimate" } | { kind: "deal"; deal: string };

/** How a figure was worked out and where the numbers came from. */
interface CardWorthNote {
  /** How it was worked out, in plain arithmetic: "120 seats x $187.50 a year". */
  how?: string;
  /** Where the numbers came from: "the Globex contract in Drive, signed Mar 2025". */
  source?: string;
}

export interface CardWorth {
  /** The figure in dollars; 0 for a figure in another currency (`other`), so no total adds it. */
  usd: number;
  /** Finite unresolved money for aggregation; null when a rate/quantity is unbounded. */
  inPlay?: number | null;
  cadence?: string;
  book: Book;
  /** What the figure rests on, in a few words: "the Globex renewal". */
  basis: string;
  /** How it was worked out and where the numbers came from. */
  note?: CardWorthNote;
  /** A figure in another currency (a deal in euros): its amount and ISO code, shown as it is. */
  other?: Money;
  /** Provenance of the figure: user override, Atlas's estimate, or deal-backed. */
  by?: CardWorthBy;
}

export interface Money {
  amount: number;
  currency: string;
}

/** The engine's figure (a card's value) as the app shows it. */
export function worthFrom(wire: WireWorth): CardWorth {
  const amount = wire.amount_cents / 100;
  const usd = wire.currency.toUpperCase() === "USD";
  const note: CardWorthNote = {
    ...(wire.how ? { how: wire.how } : {}),
    ...(wire.source ? { source: wire.source } : {}),
  };
  const by: CardWorthBy | undefined =
    wire.by === "rep"
      ? { kind: "user", ...(wire.deal_id ? { deal: wire.deal_id } : {}) }
      : wire.deal_id
        ? { kind: "deal", deal: wire.deal_id }
        : undefined;
  return {
    usd: usd ? amount : 0,
    book: wire.book,
    basis: wire.basis,
    ...(note.how || note.source ? { note } : {}),
    ...(usd ? {} : { other: { amount, currency: wire.currency.toUpperCase() } }),
    ...(by ? { by } : {}),
  };
}

/** Atlas's estimate of a card's work, in the card's book, read as a deal's figure is. */
export function worthFromEstimate(estimate: WorthEstimate, book: Book): CardWorth {
  const amount = estimate.amount_cents / 100;
  const usd = estimate.currency.toUpperCase() === "USD";
  const note: CardWorthNote = {
    ...(estimate.how ? { how: estimate.how } : {}),
    ...(estimate.source ? { source: estimate.source } : {}),
  };
  return {
    usd: usd ? amount : 0,
    book,
    basis: estimate.basis,
    ...(note.how || note.source ? { note } : {}),
    ...(usd ? {} : { other: { amount, currency: estimate.currency.toUpperCase() } }),
    by: { kind: "estimate" },
  };
}

/** What a card is worth, as the engine worked it out when Atlas proposed it or as the rep said;
 * an unknown amount can still belong to Grow or Save. */
export function worthOf(card: ApprovalCard): CardWorth | undefined {
  if (card.financial) {
    const f = card.financial;
    if (
      !f.eligible ||
      f.category === "answer" ||
      !f.category ||
      f.amount_cents === null ||
      f.amount_cents === 0 ||
      !f.currency
    )
      return undefined;
    return {
      usd: f.currency === "USD" ? f.amount_cents / 100 : 0,
      book: f.category,
      basis: f.assessment?.goal ?? "",
      inPlay:
        f.remaining_cents === null || f.remaining_cents === undefined
          ? null
          : f.remaining_cents / 100,
      cadence: f.cadence ?? "once",
      ...(f.assessment?.reason ? { note: { how: f.assessment.reason } } : {}),
      by: { kind: "deal", deal: f.outcome_id ?? card.id },
      ...(f.currency === "USD"
        ? {}
        : { other: { amount: f.amount_cents / 100, currency: f.currency } }),
    };
  }
  return card.value ? worthFrom(card.value) : undefined;
}

export { money };

const exact = ({ amount, currency }: Money): string =>
  preciseMoney(Math.round(amount * 100), currency);

/** A figure in its own currency: "$22,500", or "€12,000" for one in euros. */
export const figure = (w: Pick<CardWorth, "usd" | "other" | "inPlay" | "cadence">) => {
  const value = w.other ?? { amount: w.usd, currency: "USD" };
  const point = exact(value);
  return point + (w.cadence && w.cadence !== "once" ? `/${w.cadence}` : "");
};

/** The month at a glance: what the cards that went out this month are worth in each book (each deal
 * once), and how many times Atlas answered the user. A figure in another currency stays in `other`.
 * */
export interface Tally {
  grow: number;
  save: number;
  answers: number;
  other?: readonly OtherFigure[];
}

/** A month's figure in another currency, in its book. */
export interface OtherFigure extends Money {
  book: Book;
}

export interface WorthApi {
  /** This month's Grow and Save totals and answers; absent where nothing totals them. */
  tally?: () => Promise<Tally>;
  /** The month's money (`financial.summary`); with an area, only that work area's. */
  financial?: (area?: WorkArea) => Promise<FinancialSummary>;
}

/** This month's tally; null until the engine totals the month, and while the month holds nothing
 * yet, so the user never reads a row of zeros. */
export function useTally(): Tally | null {
  const api = useWorthApi();
  const tally = useQuery({ ...tallyQuery(api), enabled: !!api.tally }).data ?? null;
  return tally && (tally.grow || tally.save || tally.answers || tally.other?.length) ? tally : null;
}

/** The month's tally (`worth.tally`). */
export const TALLY_KEY = ["tally"] as const;

export const tallyQuery = (sources: Pick<WorthApi, "tally">) =>
  queryOptions({
    queryKey: TALLY_KEY,
    queryFn: () => sources.tally?.() ?? null,
    ...followed("money"),
  });

/** One book's figure for the month: "$31,200", "$31,200 and €12,000", "€12,000"; "$0" when the
 * book holds nothing. */
export function bookWords(tally: Tally, book: Book): string {
  const others = byCurrency(
    (tally.other ?? []).filter((figure) => figure.book === book),
    (figure) => figure.currency,
  ).map(exact);
  const dollars = tally[book];
  return figureList([...(dollars > 0 || others.length === 0 ? [usd(dollars)] : []), ...others]);
}

/** Whether a book holds any money this month, in dollars or another currency. */
export const hasMoney = (tally: Tally, book: Book): boolean =>
  tally[book] !== 0 ||
  (tally.other ?? []).some((figure) => figure.book === book && figure.amount !== 0);

/** "$22,500", "$1,172.50": dollars to the cent. */
export const usd = (n: number) => preciseMoney(Math.round(n * 100), "USD");

function dealOf(w: CardWorth): string | undefined {
  return w.by && "deal" in w.by ? w.by.deal : undefined;
}

function eachDealOnce(worths: readonly (CardWorth | undefined)[]): CardWorth[] {
  const seen = new Set<string>();
  return worths.filter((w): w is CardWorth => {
    if (!w) return false;
    const deal = dealOf(w);
    if (!deal) return true;
    if (seen.has(deal)) return false;
    seen.add(deal);
    return true;
  });
}

/** A card group's figure: the figures its cards show added, each deal
 * once, so its tag never says less or more than its cards. None when no card has a figure, or
 * when the figures mix currencies, books or cadences, which are never added: the head then shows
 * none and each card opened its own. */
export function groupWorth(cards: readonly ApprovalCard[]): CardWorth | undefined {
  const worths = eachDealOnce(cards.map(worthOf));
  const [first, ...rest] = worths;
  if (!first) return undefined;
  const currency = (w: CardWorth) => w.other?.currency ?? "USD";
  const cadence = (w: CardWorth) => w.cadence ?? "once";
  const alike = (w: CardWorth) =>
    w.book === first.book && currency(w) === currency(first) && cadence(w) === cadence(first);
  if (!rest.length) return first;
  if (!rest.every(alike)) return undefined;
  const cents = worths.reduce((sum, w) => sum + Math.round((w.other?.amount ?? w.usd) * 100), 0);
  const amount = cents / 100;
  return {
    usd: first.other ? 0 : amount,
    book: first.book,
    basis: "",
    ...(first.cadence ? { cadence: first.cadence } : {}),
    ...(first.other ? { other: { amount, currency: first.other.currency } } : {}),
    ...(worths.every((w) => w.by?.kind === "user") ? { by: { kind: "user" } } : {}),
  };
}

/** The dollars in play across the cards given, each deal once; a figure in another currency adds
 * nothing. A researched card's in-play figure is its benefit's share of the engine's one count
 * (`financial_accounting.in_play`), the count Home's money line adds, so the two never disagree. */
export function inPlay(worths: readonly (CardWorth | undefined)[]): number {
  return eachDealOnce(worths).reduce(
    (sum, w) => sum + (w.other ? 0 : w.inPlay === undefined ? w.usd : (w.inPlay ?? 0)),
    0,
  );
}

/** What is in play across the cards given, each deal once and each currency summed on its own,
 * dollars first: "$62,500 and €12,000"; null when nothing is. */
export function inPlayWords(worths: readonly (CardWorth | undefined)[]): string | null {
  const others = new Map<string, number>();
  for (const w of eachDealOnce(worths))
    if (w?.other && w.inPlay !== null)
      others.set(
        w.other.currency,
        (others.get(w.other.currency) ?? 0) + (w.inPlay ?? w.other.amount),
      );
  const dollars = inPlay(worths);
  const parts = [
    ...(dollars > 0 ? [usd(dollars)] : []),
    ...byCurrency([...others], ([currency]) => currency).map(([currency, amount]) =>
      exact({ amount, currency }),
    ),
  ];
  return parts.length ? figureList(parts) : null;
}
