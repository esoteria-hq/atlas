// Canonical financial findings classify independently from known amounts. Legacy Worth remains
// a compatibility projection; Home totals and financial breakdowns come from financial.summary.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { ApprovalCard, Worth as WireWorth, WorthEstimate } from "../../contract/generated";
import type { Book } from "../components/book-mark";
import { byCurrency, figureList, money, preciseMoney } from "../../shared/money";
import { followed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";

export interface Worth {
  /** The figure in dollars; 0 for a figure in another currency (`other`), so no total adds it. */
  usd: number;
  /** Finite unresolved money for aggregation; null when a rate/quantity is unbounded. */
  inPlay?: number | null;
  cadence?: string;
  book: Book;
  /** What the figure rests on, in a few words: "the Globex renewal". */
  basis: string;
  /** How it was worked out, in plain arithmetic: "120 seats x $187.50 a year". */
  how?: string;
  /** Where the numbers came from: "the Globex contract in Drive, signed Mar 2025". */
  source?: string;
  /** A figure in another currency (a deal in euros): its amount and ISO code, shown as it is. */
  other?: Money;
  /** The rep's own figure, which replaced Atlas's: the card says "You said". */
  yours?: boolean;
  /** The Rolodex deal it rests on, so a total counts each deal once. */
  deal?: string;
  /** Atlas's own estimate, with no open deal behind it: the line says so, and no total adds it. */
  estimate?: boolean;
}

export interface Money {
  amount: number;
  currency: string;
}

/** The engine's figure (a card's value) as the app shows it. */
export function worthFrom(wire: WireWorth): Worth {
  const amount = wire.amount_cents / 100;
  const usd = wire.currency.toUpperCase() === "USD";
  return {
    usd: usd ? amount : 0,
    book: wire.book,
    basis: wire.basis,
    how: wire.how,
    ...(wire.source ? { source: wire.source } : {}),
    ...(usd ? {} : { other: { amount, currency: wire.currency.toUpperCase() } }),
    ...(wire.by === "rep" ? { yours: true } : {}),
    ...(wire.deal_id ? { deal: wire.deal_id } : {}),
  };
}

/** Atlas's estimate of a card's work, in the card's book, read as a deal's figure is. */
export function worthFromEstimate(estimate: WorthEstimate, book: Book): Worth {
  const amount = estimate.amount_cents / 100;
  const usd = estimate.currency.toUpperCase() === "USD";
  return {
    usd: usd ? amount : 0,
    book,
    basis: estimate.basis,
    how: estimate.how,
    ...(estimate.source ? { source: estimate.source } : {}),
    ...(usd ? {} : { other: { amount, currency: estimate.currency.toUpperCase() } }),
    estimate: true,
  };
}

const SCALE: Record<string, number> = { k: 1_000, m: 1_000_000 };

/** The figure the rep typed, in whole units: "30k", "$30,000", "1.2m", "30000"; null when it
 * isn't one above zero. */
export function figureFrom(typed: string): number | null {
  const read = /^[^\d.]*([\d,]*\.?\d+)\s*([km])?\s*$/i.exec(typed.trim());
  if (!read?.[1]) return null;
  const amount = Number(read[1].replaceAll(",", "")) * (SCALE[read[2]?.toLowerCase() ?? ""] ?? 1);
  return Number.isFinite(amount) && amount > 0 ? amount : null;
}

/** What a card is worth, as the engine worked it out when Atlas proposed it or as the rep said;
 * an unknown amount can still belong to Grow or Save. */
export function worthOf(card: ApprovalCard): Worth | undefined {
  if (card.financial) {
    const f = card.financial;
    if (
      !f.eligible ||
      f.category === "answer" ||
      !f.category ||
      f.amount_cents === null ||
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
      how: f.assessment?.reason,
      deal: f.outcome_id ?? card.id,
      ...(f.currency === "USD"
        ? {}
        : { other: { amount: f.amount_cents / 100, currency: f.currency } }),
    };
  }
  return card.value ? worthFrom(card.value) : undefined;
}

export { money };

/** A figure to the cent, never rounded: "$22,500", "$184.50", "€12,000". */
const exact = ({ amount, currency }: Money): string =>
  preciseMoney(Math.round(amount * 100), currency);

/** A figure in its own currency: "$22,500", or "€12,000" for one in euros. */
export const figure = (w: Pick<Worth, "usd" | "other" | "inPlay" | "cadence">) => {
  const value = w.other ?? { amount: w.usd, currency: "USD" };
  const point = exact(value);
  return point + (w.cadence && w.cadence !== "once" ? `/${w.cadence}` : "");
};

/** The month at a glance (Akash, round 5: "a quick view of the grow/save/answer numbers"): what
 * the cards that went out this month are worth in each book (each deal once, as the engine counts
 * them: `worth.tally`), and how many times Atlas answered the rep. Dollars in `grow` and `save`; a
 * figure in another currency stays its own in `other`, never added to them. */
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

/** This month's tally; null until the engine totals the month, and while the month holds nothing
 * yet (nothing went out and nothing was answered), so a rep never reads a row of zeros. */
export function useTally(): Tally | null {
  const sources = useSources();
  const tally = useQuery({ ...tallyQuery(sources), enabled: !!sources.tally }).data ?? null;
  return tally && (tally.grow || tally.save || tally.answers || tally.other?.length) ? tally : null;
}

/** The month's tally (`worth.tally`). */
export const TALLY_KEY = ["tally"] as const;

export const tallyQuery = (sources: Pick<AtlasSources, "tally">) =>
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

/** Each deal once (its first figure given, the newest card's where cards come newest first), as
 * the month line counts deals; a figure on no deal counts on its own. */
function eachDealOnce(worths: readonly (Worth | undefined)[]): Worth[] {
  const seen = new Set<string>();
  return worths.filter((w): w is Worth => {
    if (!w) return false;
    if (!w.deal) return true;
    if (seen.has(w.deal)) return false;
    seen.add(w.deal);
    return true;
  });
}

/** A card group's figure (GLOSSARY: Card group): the figures its cards show added, each deal
 * once, so its tag never says less or more than its cards. None when no card has a figure, or
 * when the figures mix currencies, books or cadences, which are never added: the head then shows
 * none and each card opened its own. */
export function groupWorth(cards: readonly ApprovalCard[]): Worth | undefined {
  const worths = eachDealOnce(cards.map(worthOf));
  const [first, ...rest] = worths;
  if (!first) return undefined;
  const currency = (w: Worth) => w.other?.currency ?? "USD";
  const cadence = (w: Worth) => w.cadence ?? "once";
  const alike = (w: Worth) =>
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
    ...(worths.every((w) => w.yours) ? { yours: true } : {}),
  };
}

/** The dollars in play across the cards given, each deal once; a figure in another currency adds
 * nothing. A researched card's in-play figure is its benefit's share of the engine's one count
 * (`financial_accounting.in_play`), the count Home's money line adds, so the two never disagree. */
export function inPlay(worths: readonly (Worth | undefined)[]): number {
  return eachDealOnce(worths).reduce(
    (sum, w) => sum + (w.other ? 0 : w.inPlay === undefined ? w.usd : (w.inPlay ?? 0)),
    0,
  );
}

/** What is in play across the cards given, each deal once and each currency summed on its own,
 * dollars first: "$62,500 and €12,000"; null when nothing is. */
export function inPlayWords(worths: readonly (Worth | undefined)[]): string | null {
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
