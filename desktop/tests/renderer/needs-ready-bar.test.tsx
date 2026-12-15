// Dollar-sorted Needs you queue and floating Ready-for-your-yes approval bar.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApprovalCard } from "../../src/contract/generated";
import type { Need } from "../../src/renderer/api/needs";
import { NeedsReadyBar } from "../../src/renderer/app/needs/NeedsReadyBar";
import { setPressUndoMs, UNDO_MS, UNDO_SEND_KINDS, undoFor } from "../../src/renderer/store/voice";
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

const CRM_CHANGE: ApprovalCard = {
  ...EMAIL,
  id: "card-crm-change",
  kind: "crm.change",
  heading: "Allow Atlas to update Acme pilot in HubSpot?",
  summary: "Move the Acme opportunity from Proposal to Negotiation",
  yes_word: "Allow once",
  click_only: false,
  body: {
    kind: "crm.change",
    crm: {
      crm: "HubSpot",
      kind: "deal",
      record: "deal Acme pilot",
      name: "Acme pilot",
      changes: [{ field: "stage", label: "Stage", old: "Proposal", new: "Negotiation" }],
      note: null,
      stages: [],
    },
  },
};

const TOOL_ACTION: ApprovalCard = {
  ...EMAIL,
  id: "card-tool-action",
  kind: "tool.action",
  heading: "Allow Atlas to create the Linear issue Acme needs SSO?",
  summary: "Make a Linear issue: Acme needs SSO",
  yes_word: "Allow once",
  click_only: false,
  body: {
    kind: "tool.action",
    tool_action: {
      app: "Linear",
      lines: [{ label: "Title", value: "Acme needs SSO" }],
    },
  },
};

const FINANCE_WRITE: ApprovalCard = {
  ...EMAIL,
  id: "card-finance-write",
  kind: "finance.write",
  heading: "Allow Atlas to update the Brex expense memo?",
  summary: "Set memo on Brex expense #412",
  yes_word: "Approve",
  click_only: true,
  body: {
    kind: "finance.write",
    finance: {
      app: "Brex",
      action: "memo_set",
      lines: [{ label: "New memo", value: "Q4 offsite travel" }],
      money: null,
      warnings: [],
      outcome: null,
    },
  },
};

const FINANCE_BUY: ApprovalCard = {
  ...EMAIL,
  id: "card-finance-buy",
  kind: "finance.buy",
  heading: "Allow Atlas to buy a SaaStr Annual 2027 ticket?",
  summary: "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00",
  yes_word: "Buy",
  yes_key: "Buy $399.00",
  click_only: true,
  body: {
    kind: "finance.buy",
    purchase: {
      provider: "ramp",
      app: "Ramp",
      item: "SaaStr Annual 2027 ticket",
      merchant: "SaaStr",
      site: "https://saastr.example",
      amount: { amount_minor: 39900, currency: "USD", display: "$399.00" },
      lines: [{ label: "1 x SaaStr Annual 2027 ticket", value: "$399.00" }],
      card: "Ramp Agent Card (Software)",
      pay_with: ["Ramp Agent Card (Software)"],
      status: null,
      test: false,
      outcome: null,
      confirmation: null,
    },
  },
};

const CREDITS_SPEND: ApprovalCard = {
  ...EMAIL,
  id: "card-credits-spend",
  kind: "credits.spend",
  heading: "Allow Atlas to spend 200 Apollo credits?",
  summary: "Get emails from Apollo for Sustainability heads",
  yes_word: "Spend credits",
  click_only: true,
  body: {
    kind: "credits.spend",
    spend: {
      app: "Apollo",
      action: "Get work emails",
      prospect_list: "Sustainability heads",
      count: 200,
      most: 200,
      unit: "people",
      credits_each: 1,
      estimated_credits: 200,
      balance: 1250,
      left_out: 0,
      warnings: [],
      outcome: null,
    },
  },
};

const NON_PAYMENT_OUTBOUND_KINDS: readonly ApprovalCard["kind"][] = [
  "email.send",
  "slack.send",
  "imessage.send",
  "browser.send",
  "instantly.send",
  "crm.change",
  "tool.action",
  "calendar.change",
  "app.launch",
  "google.request",
  "microsoft.request",
  "notes.append",
];

const IMMEDIATE_ONLY_KINDS: readonly ApprovalCard["kind"][] = [
  "finance.write",
  "finance.buy",
  "credits.spend",
  "rule.change",
  "screen_control.lease",
  "skill.save",
  "lessons.offer",
  "mac_app.use",
  "auto_review.action",
];

function approvalNeed(card: ApprovalCard): Need {
  return {
    from: "approval",
    key: `card:${card.id}`,
    when: "today",
    kind: "yes",
    at: card.proposed_at,
    part: { kind: "approval", card, deciding: false, problem: null },
  };
}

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
    const voidOrb = bar.querySelector("[data-void-orb]");
    expect(voidOrb).not.toBeNull();
    expect(voidOrb?.className).toContain("grayscale");
    expect(voidOrb?.className).toContain("invert");

    setPressUndoMs(UNDO_MS);
    await user.click(within(bar).getByRole("button", { name: /Send/i }));

    await waitFor(() => expect(within(bar).getByRole("button", { name: "Undo" })).toBeVisible());
    expect(bar).toHaveTextContent(/Sending in \d+ s/);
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

  it("covers all non-payment outbound kinds in UNDO_SEND_KINDS and excludes payment and click-only kinds", () => {
    setPressUndoMs(UNDO_MS);
    for (const kind of NON_PAYMENT_OUTBOUND_KINDS) {
      expect(UNDO_SEND_KINDS.has(kind), kind).toBe(true);
      const card = { ...EMAIL, id: `card-${kind}`, kind };
      expect(
        undoFor({
          target: card.id,
          verb: "approve",
          words: "Send",
          at: Date.now(),
          pressed: true,
          submission: { reviewedCard: card },
        }),
        kind,
      ).toBe(UNDO_MS);
    }

    for (const kind of IMMEDIATE_ONLY_KINDS) {
      expect(UNDO_SEND_KINDS.has(kind), kind).toBe(false);
      const card = { ...EMAIL, id: `card-${kind}`, kind, click_only: true };
      expect(
        undoFor({
          target: card.id,
          verb: "approve",
          words: "Approve",
          at: Date.now(),
          pressed: true,
          submission: { reviewedCard: card },
        }),
        kind,
      ).toBe(0);
    }
  });

  it.each([
    ["crm.change", CRM_CHANGE],
    ["tool.action", TOOL_ACTION],
  ] as const)(
    "enters the 5s Undo countdown when pressing Approve on %s and cancels cleanly on Undo",
    async (_label, cardFixture) => {
      const engine = new FakeEngine();
      engine.cards.set(cardFixture.id, structuredClone(cardFixture));

      const { user } = await openMainWindow({ engine });
      await railTo(user, /^Needs you/);

      const bar = await screen.findByRole("region", { name: "Ready for your yes" });
      setPressUndoMs(UNDO_MS);
      await user.click(within(bar).getByRole("button", { name: new RegExp(cardFixture.yes_word) }));

      await waitFor(() => expect(within(bar).getByRole("button", { name: "Undo" })).toBeVisible());
      expect(bar).toHaveTextContent(/Sending in \d+ s/);
      expect(engine.decisions).toHaveLength(0);

      await user.click(within(bar).getByRole("button", { name: "Undo" }));
      expect(engine.decisions).toHaveLength(0);
      expect(within(bar).queryByRole("button", { name: "Undo" })).toBeNull();
    },
  );

  it.each([
    ["finance.write", FINANCE_WRITE],
    ["finance.buy", FINANCE_BUY],
    ["credits.spend", CREDITS_SPEND],
  ] as const)(
    "acts immediately without a 5s Undo countdown when pressing Approve on %s",
    async (_label, cardFixture) => {
      const engine = new FakeEngine();
      engine.cards.set(cardFixture.id, structuredClone(cardFixture));

      const { user } = await openMainWindow({ engine });
      await railTo(user, /^Needs you/);

      const bar = await screen.findByRole("region", { name: "Ready for your yes" });
      setPressUndoMs(UNDO_MS);
      await user.click(within(bar).getByRole("button", { name: new RegExp(cardFixture.yes_word) }));

      await waitFor(() => expect(engine.decisions).toHaveLength(1));
      expect(engine.decisions[0]).toMatchObject({
        approval_id: cardFixture.id,
        decision: "approve",
        by: "pressed",
      });
      expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
    },
  );

  it("opens a collapsed inline card via onOpenCard or its need row when no open card is mounted", async () => {
    const previousAtlas = window.atlas;
    window.atlas = { ...previousAtlas, platform: "darwin" } as typeof window.atlas;
    try {
      const user = userEvent.setup();
      const onOpenCard = vi.fn();
      const need = approvalNeed(CRM_CHANGE);

      const { rerender } = render(<NeedsReadyBar need={need} onOpenCard={onOpenCard} />);
      await user.click(screen.getByRole("button", { name: /Allow once/ }));
      expect(onOpenCard).toHaveBeenCalledWith(CRM_CHANGE.id);

      const onRowClick = vi.fn();
      rerender(
        <>
          <button type="button" data-need-row={need.key} onClick={onRowClick}>
            Collapsed row
          </button>
          <NeedsReadyBar need={need} />
        </>,
      );
      await user.click(screen.getByRole("button", { name: /Allow once/ }));
      expect(onRowClick).toHaveBeenCalledTimes(1);
    } finally {
      window.atlas = previousAtlas;
    }
  });
});
