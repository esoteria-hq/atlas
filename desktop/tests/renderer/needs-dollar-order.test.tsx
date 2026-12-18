// Dollar-sorted Needs you queue without a floating Ready-for-your-yes bar.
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

describe("Needs you dollar sorting", () => {
  it("opens the highest-dollar card first without rendering a floating Ready for your yes bar", async () => {
    const engine = new FakeEngine();
    engine.cards.set(NO_MONEY_NEWEST.id, structuredClone(NO_MONEY_NEWEST));
    engine.cards.set(SAVE_CREDIT.id, structuredClone(SAVE_CREDIT));
    engine.cards.set(GROW_SOW.id, structuredClone(GROW_SOW));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const openCard = await screen.findByRole("region", { name: GROW_SOW.summary });
    expect(openCard).toHaveTextContent("$48,000");
    expect(openCard).toHaveTextContent("Grow");
    expect(screen.queryByRole("region", { name: "Ready for your yes" })).toBeNull();

    setPressUndoMs(UNDO_MS);
    await user.click(within(openCard).getByRole("button", { name: /^Send$/ }));

    await waitFor(() =>
      expect(within(openCard).getByRole("button", { name: "Undo" })).toBeVisible(),
    );
    expect(screen.queryByRole("region", { name: "Ready for your yes" })).toBeNull();
    expect(engine.decisions).toHaveLength(0);

    await user.click(within(openCard).getByRole("button", { name: "Undo" }));
    expect(engine.decisions).toHaveLength(0);
    expect(within(openCard).queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("keeps the floating bar absent across filter tabs and sends from the card", async () => {
    const engine = new FakeEngine();
    engine.cards.set(GROW_SOW.id, structuredClone(GROW_SOW));

    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    await screen.findByRole("region", { name: GROW_SOW.summary });
    await user.click(within(screen.getByRole("tablist")).getByRole("tab", { name: /^Approvals/ }));

    const openCard = await screen.findByRole("region", { name: GROW_SOW.summary });
    expect(screen.queryByRole("region", { name: "Ready for your yes" })).toBeNull();

    await user.click(within(openCard).getByRole("button", { name: /^Send$/ }));
    await waitFor(() => expect(engine.decisions).toHaveLength(1));
  });
});
