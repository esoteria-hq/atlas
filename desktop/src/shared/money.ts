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

/** About how many of each currency make a dollar, kept by hand: good enough to put figures in order
 * and for nothing else, so no figure made from it is ever shown or added up. */
const ABOUT_A_DOLLAR: Readonly<Record<string, number>> = {
  AED: 3.7,
  ARS: 1600,
  AUD: 1.5,
  BDT: 122,
  BGN: 1.7,
  BHD: 0.4,
  BRL: 5.5,
  CAD: 1.4,
  CHF: 0.8,
  CLP: 950,
  CNY: 7,
  COP: 4000,
  CRC: 505,
  CZK: 21,
  DKK: 6.5,
  DOP: 63,
  EGP: 48,
  ETB: 150,
  EUR: 0.87,
  GBP: 0.76,
  GEL: 2.7,
  GHS: 11,
  GTQ: 7.7,
  HKD: 7.8,
  HUF: 335,
  IDR: 16_500,
  ILS: 3.4,
  INR: 88,
  IRR: 1_000_000,
  ISK: 122,
  JOD: 0.7,
  JPY: 152,
  KES: 130,
  KRW: 1420,
  KWD: 0.3,
  KZT: 510,
  LBP: 89_500,
  LKR: 305,
  MAD: 9.2,
  MXN: 18,
  MYR: 4.2,
  NGN: 1450,
  NOK: 10,
  NZD: 1.75,
  OMR: 0.4,
  PEN: 3.4,
  PHP: 58,
  PKR: 280,
  PLN: 3.7,
  PYG: 7100,
  QAR: 3.6,
  RON: 4.4,
  RSD: 102,
  RUB: 80,
  SAR: 3.75,
  SEK: 9.5,
  SGD: 1.3,
  THB: 32,
  TND: 2.9,
  TRY: 50,
  TWD: 31,
  TZS: 2450,
  UAH: 42,
  UGX: 3600,
  USD: 1,
  UYU: 40,
  VND: 26_000,
  XAF: 570,
  XOF: 570,
  ZAR: 17.3,
};

/** Roughly what an amount is in dollars, only to order it beside others: 10,000 yen comes after
 * $900. 0 for a currency not listed, which can't be put in order. */
export const roughDollars = (amount: number, currency: string): number => {
  const each = ABOUT_A_DOLLAR[currency.toUpperCase()];
  return each ? amount / each : 0;
};
