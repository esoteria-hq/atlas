// The dots a row's empty cells leave at its end go, in no more time than the row is long.
import { expect, it } from "vitest";
import { withoutEndDots } from "../../src/renderer/lib/end-dots";

it.each([
  ["Acme \u00b7 $12,000 \u00b7  \u00b7 ", "Acme \u00b7 $12,000"],
  ["\u00b7 \u00b7 \u00b7", ""],
  ["Acme", "Acme"],
  ["", ""],
])("%j ends as %j", (row, said) => {
  expect(withoutEndDots(row)).toBe(said);
});

it("takes a long run of them in its stride", () => {
  const before = performance.now();
  expect(withoutEndDots(`${"\u00b7 ".repeat(50_000)}x`)).toHaveLength(100_001);
  expect(performance.now() - before).toBeLessThan(100);
});
