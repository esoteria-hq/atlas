// A card's decisions answer for themselves: a refused Not now or Dismiss says the engine's
// reason on the card and leaves it as it was, and a suggestion's Add routine waits out the shared
// five-second Undo before it goes.
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { setPressUndoMs } from "../../src/renderer/store/voice";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { openMainWindow, railTo, shownCard, actOf } from "./open-main-window";

afterEach(() => vi.useRealTimers());

it.each(["Not now", "Dismiss"])(
  "a refused %s says the engine's reason on the card and leaves it there",
  async (key) => {
    const engine = new FakeEngine();
    reviewingCard(engine);
    const owner = engine.executions.get("pricing-review");
    if (!owner) throw new Error("Expected the pricing card");
    owner.task.status = "completed";
    const { user } = await openMainWindow({ engine });
    const card = within(await shownCard("Pricing follow-up"));
    // The engine let the work go meanwhile: the card's decision is refused.
    engine.tasks.delete("pricing-review");

    // The card's own key comes after the keys of the approval card its work prepared.
    const own = () => card.getAllByRole("button", { name: key }).at(-1) as HTMLElement;
    await card.findAllByRole("button", { name: key });
    await user.click(own());

    expect(await card.findByRole("alert")).toHaveTextContent("This card is no longer kept.");
    expect(own()).toBeEnabled();
    // Still there, open under its row on Home.
    expect(screen.getByRole("button", { name: actOf("Pricing follow-up") })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  },
);

it("a suggestion's Add routine waits five seconds with Undo; Undo keeps the suggestion", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.work.suggestions = [
    {
      id: "deals-gone-cold",
      area: "sales",
      name: "Deals gone cold",
      what: "finds the open deals whose people went quiet",
      cadence: "every Monday at 9 am",
      evidence: "3 open deals went quiet.",
      turns_on: null,
    },
  ];
  await openMainWindow({ engine });
  setPressUndoMs(5_000);
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  await railTo(user, "Routines");
  const offer = within(await shownCard("Deals gone cold"));

  await user.click(offer.getByRole("button", { name: "Add routine" }));
  expect(offer.getByRole("status")).toHaveTextContent("Adding the routine in 5 s");
  await user.click(offer.getByRole("button", { name: "Undo" }));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(6_000);
  });
  expect(engine.requests.some((r) => r.method === "routine.suggestion_add")).toBe(false);

  await user.click(offer.getByRole("button", { name: "Add routine" }));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(6_000);
  });
  expect(engine.requests.filter((r) => r.method === "routine.suggestion_add")).toHaveLength(1);
  setPressUndoMs(0);
});
