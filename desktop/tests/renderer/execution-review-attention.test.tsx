// Not now sets a result card aside, never the approval card its work prepared.
import { screen, within, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openCard, openMainWindow, railTo, shownCard } from "./open-main-window";
import { PRICING_DRAFT, reviewingCard } from "./fake-execution-reviews";

it("Not now sets a result aside and leaves the approval card its work prepared waiting", async () => {
  const engine = new FakeEngine();
  reviewingCard(engine);
  const { user } = await openMainWindow({ engine });
  // One card at a time stands over Home's row.
  expect(await shownCard(PRICING_DRAFT.summary)).toBeVisible();
  const result = within(await shownCard("Pricing follow-up"));
  await user.click(result.getByRole("button", { name: "More" }));
  await user.click(await screen.findByRole("menuitem", { name: "Not now" }));
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: "Pricing follow-up" })).not.toBeInTheDocument(),
  );
  expect(screen.getByText(/^1 to approve$/)).toBeInTheDocument();
  expect(engine.decisions).toMatchObject([]);
  const stored = engine.executions.get("pricing-review");
  if (!stored) throw new Error("Expected the postponed work");
  expect(stored.reviews?.[0]?.status).toBe("pending");

  await railTo(user, /^Needs you/);
  expect(await openCard(user, PRICING_DRAFT.summary)).toBeVisible();
  expect(screen.getAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(1);
  await railTo(user, "Home");
  stored.disposition = { kind: "set_aside", until: Date.now() / 1000 - 1 };
  expect(await screen.findByRole("button", { name: "Pricing follow-up" })).toBeVisible();
  expect(document.querySelectorAll("[data-need-row]")).toHaveLength(1);
  await shownCard("Pricing follow-up");
  expect(screen.queryAllByRole("region", { name: PRICING_DRAFT.summary })).toHaveLength(0);
  expect(engine.decisions).toMatchObject([]);
});
