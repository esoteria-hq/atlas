// Amounts of the Atlas balance as the rep reads them: exact millionths of a dollar, in dollars.

/** Millionths of a dollar in a cent. */
const CENT = 10_000;

/** `micro` millionths of a dollar in dollars: whole cents with two decimals ("$1,000.00"), a
 * fraction of a cent with as many as it needs ("$0.412"). */
export function dollars(micro: number): string {
  return (micro / 1_000_000).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: micro % CENT === 0 ? 2 : 6,
  });
}
