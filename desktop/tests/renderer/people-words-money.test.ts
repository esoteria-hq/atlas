// A deal's amount in the Rolodex is money, and money is never rounded (shared/money.ts): whole
// amounts print bare, anything else with both cents.
import { expect, it } from "vitest";
import { fmtAmount } from "../../src/renderer/app/rolodex/people-words";

it("prints a whole deal amount without cents", () => {
  expect(fmtAmount(48000, "USD")).toBe("$48,000");
  expect(fmtAmount(1200, "eur")).toBe("€1,200");
  expect(fmtAmount(9000, "XDR")).toBe("9,000 XDR");
});

it("keeps CHF amounts exact across runtime currency-data versions", () => {
  // CLDR 49 added the CHF narrow symbol Fr.; older runtimes retain its code.
  expect(["9,000 CHF", "Fr.9,000"]).toContain(fmtAmount(9000, "CHF"));
  expect(["9,000.50 CHF", "Fr.9,000.50"]).toContain(fmtAmount(9000.5, "chf"));
});

it("keeps a deal's cents, always two digits", () => {
  expect(fmtAmount(1172.5, "USD")).toBe("$1,172.50");
  expect(fmtAmount(48000.29, null)).toBe("$48,000.29");
  expect(fmtAmount(0.1 + 0.2, "USD")).toBe("$0.30");
  expect(fmtAmount(99.99, "GBP")).toBe("£99.99");
  expect(fmtAmount(9000.5, "XDR")).toBe("9,000.50 XDR");
});

it("prints a malformed currency code after the figure instead of throwing", () => {
  expect(() => fmtAmount(1172.5, "US$")).not.toThrow();
  expect(fmtAmount(1172.5, "US$")).toBe("1,172.50 US$");
  expect(fmtAmount(48000, "dollars")).toBe("48,000 DOLLARS");
  expect(fmtAmount(99.5, "")).toBe("$99.50");
  expect(fmtAmount(-184.5, "x1")).toBe("−184.50 X1");
});
