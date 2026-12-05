// A figure as the user reads it, in main and the renderer alike: in its own currency ("$22,500",
// "€12,000", "9,500 XDR"), or a plain number for a figure the user said with no currency
// ("30,000"), which the engine sets in the deal's own currency or asks which (approval.value).

const whole = (amount: number) => Math.round(amount).toLocaleString("en-US");

/** A currency's own sign, as Intl knows it ("$", "€", "₹"), or null where it has none but its code
 * (XDR): never a sign written in by hand (R33). */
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

/** "$22,500", "€12,000", "₹1,234,567", "9,500 XDR": each figure in its own currency. */
export function money({ amount, currency }: { amount: number; currency: string }): string {
  const sign = signOf(currency);
  return sign ? `${sign}${whole(amount)}` : `${whole(amount)} ${currency}`;
}

/** The rep's spoken figure: in its currency when they named one, else the number alone. */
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

/** An amount in its currency's own minor units, as the engine reads a money app's (a yen has none,
 * a dinar three), printed as `preciseMoney` prints cents: "¥120,000", "$8,500.50". */
export function minorMoney(minor: number, currency: string): string {
  if (minor < 0) return `−${minorMoney(-minor, currency)}`;
  const digits = fractionDigits(currency);
  const unit = 10 ** digits;
  if (minor % unit === 0) return money({ amount: minor / unit, currency });
  const fraction = (minor / unit).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  const sign = signOf(currency);
  return sign ? `${sign}${fraction}` : `${fraction} ${currency}`;
}

/** How many decimals a currency has, as Intl knows it; two where it doesn't know the code. */
function fractionDigits(currency: string): number {
  try {
    return (
      new Intl.NumberFormat("en-US", { style: "currency", currency }).resolvedOptions()
        .maximumFractionDigits ?? 2
    );
  } catch {
    return 2;
  }
}

/** The profile's own currency, whose figure leads a list of several. */
export const OWN_CURRENCY = "USD";

/** One order for figures in several currencies, on every page (R90): the profile's own currency
 * first, then the others by their code's alphabet. */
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

/** Figures in several currencies read as a list (R90): one alone, two joined by "and", three or
 * more as English writes a list ("$1,323,067.89, €12,000, and ₹250,000"). Never added. */
export function figureList(parts: readonly string[]): string {
  if (parts.length <= 2) return parts.join(" and ");
  return new Intl.ListFormat("en", { style: "long", type: "conjunction" }).format(parts);
}
