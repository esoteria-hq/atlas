// A card's decisions answer for themselves: a refused Not now or Dismiss says the engine's reason.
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
    engine.tasks.delete("pricing-review");

    if (key === "Not now") {
      await user.click(card.getByRole("button", { name: "More" }));
      await user.click(await screen.findByRole("menuitem", { name: "Not now" }));
    } else {
      await user.click(card.getByRole("button", { name: key }));
    }

    expect(await card.findByRole("alert")).toHaveTextContent("This card is no longer kept.");
    if (key === "Dismiss") expect(card.getByRole("button", { name: "Dismiss" })).toBeEnabled();
    else expect(card.getByRole("button", { name: "More" })).toBeEnabled();
    expect(screen.getByRole("button", { name: actOf("Pricing follow-up") })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
  },
);
