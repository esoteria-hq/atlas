// Leaves packed on a lane: one under another down a column, then on into the next.
import { expect, it } from "vitest";
import { packedWidth } from "../../src/renderer/lib/use-packed";

const leaf = (tall: number, wide = 300) => ({ tall, wide });

it("stands leaves under each other while they fit, with a gap, and starts a column when not", () => {
  expect(packedWidth([leaf(100), leaf(100)], 212)).toBe(300);
  expect(packedWidth([leaf(100), leaf(100)], 211)).toBe(612);
});

it("a column is as wide as its widest leaf, and one too tall for it takes a column whole", () => {
  expect(packedWidth([leaf(100, 200), leaf(80, 260), leaf(900)], 300)).toBe(260 + 12 + 300);
  expect(packedWidth([], 300)).toBe(0);
});
