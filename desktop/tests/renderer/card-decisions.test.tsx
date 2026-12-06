// A card's decisions answer for themselves: a refused Not now or Dismiss says the engine's
// reason on the card and leaves it as it was.
import { screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { reviewingCard } from "./fake-execution-reviews";
import { openMainWindow, shownCard, actOf } from "./open-main-window";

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
