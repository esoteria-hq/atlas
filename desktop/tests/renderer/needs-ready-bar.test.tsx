// Dollar-sorted Needs you queue and floating Ready-for-your-yes approval bar.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import { setPressUndoMs, UNDO_MS } from "../../src/renderer/store/voice";
import { EMAIL, NOW } from "./approvals-world";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

const GROW_SOW: ApprovalCard = {
  ...EMAIL,
  id: "card-grow-48k",
  heading: "Send Claire the pilot SOW",
  summary: "Send Claire the pilot SOW",
  proposed_at: NOW - 3600,
  category: "grow",
  value: {
    deal_id: "deal-redwood",
    amount_cents: 4_800_000,
    currency: "USD",
    book: "grow",
    basis: "Redwood pilot SOW",
    how: "$48,000 pilot proposal",
    source: "HubSpot",
    by: "atlas",
  },
};

const SAVE_CREDIT: ApprovalCard = {
  ...EMAIL,
  id: "card-save-24k",
  heading: "Claim the Sora Freight credit",
  summary: "Claim the Sora Freight credit",
  proposed_at: NOW - 1200,
  category: "save",
  value: {
    deal_id: null,
    amount_cents: 2_450_000,
    currency: "USD",
    book: "save",
    basis: "Ramp #8814 vs QuickBooks INV-4092",
    how: "Duplicate freight billing",
    source: "Ramp",
    by: "atlas",
  },
};

const NO_MONEY_NEWEST: ApprovalCard = {
  ...EMAIL,
  id: "card-plain",
  heading: "Reply to team lunch thread",
  summary: "Reply to team lunch thread",
  proposed_at: NOW - 60,
  category: "answer",
};

afterEach(() => setPressUndoMs(0));

describe("Needs you dollar sorting and Ready bar", () => {
  it("opens the highest-dollar card first and shows the Ready for your yes approval bar", async () => {
    const engine = new FakeEngine();
    engine.cards.set(NO_MONEY_NEWEST.id, structuredClone(NO_MONEY_NEWEST));
    engine.cards.set(SAVE_CREDIT.id, structuredClone(SAVE_CREDIT));
    engine.cards.set(GROW_SOW.id, structuredClone(GROW_SOW));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const openCard = await screen.findByRole("region", { name: GROW_SOW.summary });
    expect(openCard).toHaveTextContent("$48,000");
    expect(openCard).toHaveTextContent("Grow");

    const bar = await screen.findByRole("region", { name: "Ready for your yes" });
    expect(bar).toHaveTextContent("Ready for your yes");
    expect(bar).toHaveTextContent("$48,000");
    expect(bar).toHaveTextContent("Grow");

    setPressUndoMs(UNDO_MS);
    await user.click(within(bar).getByRole("button", { name: /Send/i }));

    await waitFor(() => expect(within(bar).getByRole("button", { name: "Undo" })).toBeVisible());
    expect(engine.decisions).toHaveLength(0);

    await user.click(within(bar).getByRole("button", { name: "Undo" }));
    expect(engine.decisions).toHaveLength(0);
    expect(within(bar).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("hides the Ready bar when switching to Done or when no approval is waiting", async () => {
    const engine = new FakeEngine();
    engine.cards.set(GROW_SOW.id, structuredClone(GROW_SOW));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    await screen.findByRole("region", { name: "Ready for your yes" });
    await user.click(within(screen.getByRole("tablist")).getByRole("tab", { name: /^Approvals/ }));
    expect(screen.getByRole("region", { name: "Ready for your yes" })).toBeInTheDocument();

    const bar = screen.getByRole("region", { name: "Ready for your yes" });
    await user.click(within(bar).getByRole("button", { name: /Send/i }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
    await waitFor(() =>
      expect(screen.queryByRole("region", { name: "Ready for your yes" })).toBeNull(),
    );
  });
});
