import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { wireRecord } from "./fake-trail-engine";
import { openMainWindow, searchTo } from "./open-main-window";

it("folds How? before closing the receipt even while the Escape layers are updating", async () => {
  const engine = new FakeEngine();
  const title = "Sent the sample pilot terms";
  engine.trail.records = [
    wireRecord({
      id: "card:pilot",
      kind: "did",
      at: Date.now() / 1000 - 60,
      text: title,
      out: true,
      financial: {
        status: "assessed",
        revision: 1,
        assessed_revision: 1,
        eligible: true,
        category: "grow",
        amount_cents: 80_000,
        currency: "USD",
        cadence: "once",
        outcome_id: null,
        aggregate_cents: 80_000,
        remaining_cents: 80_000,
        error: null,
        assessment: {
          reason: "The sample pilot earns a fee.",
          goal: "Earn the pilot fee",
          success_condition: "The sample pilot is approved.",
          sources: [],
          assumptions: [],
          uncertainty: "",
          calculation: "$800",
          relevance: "",
        },
      },
    }),
  ];
  const { user } = await openMainWindow({ engine });
  await searchTo(user, "What Atlas did");
  const row = await screen.findByRole("button", { name: title });
  await user.click(row);
  const receipt = screen.getByRole("article", { name: title });
  const how = within(receipt).getByRole("button", { name: "How?" });

  const holdLayerUpdate = (event: Event) => event.stopImmediatePropagation();
  document.addEventListener("dismissableLayer.update", holdLayerUpdate, true);
  try {
    await user.click(how);
    const hide = within(receipt).getByRole("button", { name: "Hide" });
    expect(hide).toHaveFocus();
    expect(within(receipt).getByText("Counts when")).toBeVisible();
    fireEvent.keyDown(hide, { key: "Escape" });
  } finally {
    document.removeEventListener("dismissableLayer.update", holdLayerUpdate, true);
  }

  expect(receipt).toBeVisible();
  expect(within(receipt).queryByText("Counts when")).toBeNull();
  expect(within(receipt).getByRole("button", { name: "How?" })).toHaveFocus();
  await user.keyboard("{Escape}");
  expect(receipt).not.toBeInTheDocument();
  expect(row).toHaveFocus();
});
