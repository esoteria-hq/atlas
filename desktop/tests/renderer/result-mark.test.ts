// The icon and ink of a thing Atlas found, the same on Home, on Needs you and on its open card.
import { expect, it } from "vitest";
import type { ExecutionCard } from "../../src/contract/generated";
import { resultIcon, resultLight } from "../../src/renderer/app/cards/result-mark";

const work = (more: Partial<ExecutionCard>) =>
  ({ origin: { kind: "event", id: "x" }, about: null, ...more }) as ExecutionCard;

it("is amber while it is the user's move, whatever it was found in", () => {
  expect(resultLight(work({ your_move: "Approve the staging key" }))).toBe("amber");
  expect(resultLight(work({}))).toBe("lake");
});

it("wears its routine's icon, else a page's", () => {
  expect(resultIcon(work({ origin: { kind: "routine", id: "r" } }))).toBe("repeat");
  expect(resultIcon(work({}))).toBe("doc");
});
