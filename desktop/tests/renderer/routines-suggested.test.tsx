// Suggested by Atlas on Routines: an opened suggestion says the people or companies its evidence
// names and its money, as an area page's Atlas noticed tile draws them, and nothing more when the
// engine sends neither.
import { within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { RoutineSuggestion } from "../../src/renderer/api/routines";
import { FakeRoutines } from "./fake-routines";
import { openOffer } from "./open-main-window";
import { BUILT_INS, MARKET, NOW, PIPELINE, openRoutines } from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

const RENEWALS: RoutineSuggestion = {
  id: "renewals-closing-soon",
  name: "Renewals closing soon",
  what: "watches the renewals closing in the next two months",
  cadence: "every Monday at 10 am",
  evidence: "Brightwell renewal closes on 12 December, in 24 days.",
  subjects: [
    { name: "Dana Whitfield", page: "people/dana-whitfield.md" },
    { name: "Omar Reyes", page: "people/omar-reyes.md" },
  ],
  figure: { book: "save", amount_cents: 4_800_000, currency: "USD" },
};

it("says the people its evidence names and what is at stake, and nothing for one with neither", async () => {
  const routines = new FakeRoutines([MARKET, ...BUILT_INS], [PIPELINE, RENEWALS]);
  const { user } = await openRoutines(routines);
  const offer = await openOffer(user, "Renewals closing soon");
  const stakes = offer.querySelector("[data-suggestion-stakes]");
  expect(stakes).toHaveTextContent("Dana Whitfield and Omar Reyes");
  expect(stakes?.querySelector("[data-row-money]")).toHaveTextContent("Save $48,000");
  expect([...(stakes?.querySelectorAll("[data-face]") ?? [])].map((f) => f.textContent)).toEqual([
    "DW",
    "OR",
  ]);

  await user.click(within(offer).getByRole("button", { name: "Close card" }));
  const plain = await openOffer(user, "Friday pipeline recap");
  expect(plain.querySelector("[data-suggestion-stakes]")).toBeNull();
});
