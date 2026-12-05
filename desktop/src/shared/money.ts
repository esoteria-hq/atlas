// A figure as the user reads it, in its own currency or as a plain number, in main and the
// renderer.

const whole = (amount: number) => Math.round(amount).toLocaleString("en-US");

function signOf(currency: string): string | null {
  try {
    const sign = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      currencyDisplay: "narrowSymbol",
    })
      .formatToParts(0)
      .find((part) => part.type === "currency")?.value;
    return sign && sign !== currency ? sign : null;
  } catch {
    return null;
  }
}

export function money({ amount, currency }: { amount: number; currency: string }): string {
  const sign = signOf(currency);
  return sign ? `${sign}${whole(amount)}` : `${whole(amount)} ${currency}`;
}

export const spokenFigure = (amount: number, currency: string | null): string =>
  currency ? money({ amount, currency }) : whole(amount);

/** Money is never rounded: whole dollars print bare ("$22,500"), anything else with both cents
 * ("$1,172.50", never "$1,172.5"); a signed correction keeps its minus ("−$184.50"). */
export function preciseMoney(cents: number, currency: string): string {
  if (cents < 0) return `−${preciseMoney(-cents, currency)}`;
  if (cents % 100 === 0) return money({ amount: cents / 100, currency });
  const fraction = (cents / 100).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const sign = signOf(currency);
  return sign ? `${sign}${fraction}` : `${fraction} ${currency}`;
}

export const OWN_CURRENCY = "USD";

/** One order for figures in several currencies, on every page: the profile's own currency first,
 * then the others by their code's alphabet. */
export function byCurrency<T>(figures: readonly T[], currencyOf: (figure: T) => string): T[] {
  return [...figures].sort((a, b) => {
    const x = currencyOf(a);
    const y = currencyOf(b);
    if (x === y) return 0;
    if (x === OWN_CURRENCY) return -1;
    if (y === OWN_CURRENCY) return 1;
    return x < y ? -1 : 1;
  });
}

/** Figures in several currencies as a list: two joined by "and", three or more as English writes
 * a list ("$1,323,067.89, €12,000, and ₹250,000"). Never added. */
export function figureList(parts: readonly string[]): string {
  if (parts.length <= 2) return parts.join(" and ");
  return new Intl.ListFormat("en", { style: "long", type: "conjunction" }).format(parts);
}
