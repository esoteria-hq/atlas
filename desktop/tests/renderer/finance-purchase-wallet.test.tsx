// Multi-wallet purchase card switching, enriched details, expiry reprice, and older card compat.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ApprovalCard,
  ApprovalSelectWalletParams,
  FinancePurchase,
} from "../../src/contract/generated";
import { EngineContext } from "../../src/renderer/api/engine-context";
import { PurchaseShown } from "../../src/renderer/app/approvals/FinanceCard";
import { PictureContext } from "../../src/renderer/app/approvals/BrowserCard";
import { EngineClient } from "../../src/shared/engine-client";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const NO_PICTURE = async () => null;

const BASE_PURCHASE: FinancePurchase = {
  provider: "vault_card",
  app: "Vault",
  merchant: "Northwind Supply",
  site: "https://northwind.example/kettle",
  item: "Fellow Stagg Kettle",
  amount: { amount_minor: 16500, currency: "USD", display: "$165.00" },
  card: "Visa ending 4242",
  pay_with: ["Visa ·· 4242", "Shop Pay", "Ramp"],
  lines: [
    { label: "Item", value: "Fellow Stagg Kettle" },
    { label: "Total", value: "$165.00" },
  ],
  status: null,
  test: false,
  outcome: null,
  confirmation: null,
  wallet_options: [
    {
      id: "visa-4242",
      label: "Visa ·· 4242",
      provider: "vault_card",
      brand: "Visa",
      last4: "4242",
      hint: "Default",
      selected: true,
    },
    {
      id: "shop-pay",
      label: "Shop Pay",
      provider: "shop_pay",
      brand: "Visa",
      last4: "4242",
      hint: "Visa 4242",
      selected: false,
    },
    {
      id: "ramp-corp",
      label: "Ramp",
      provider: "ramp",
      brand: "Ramp",
      last4: "8810",
      hint: "Travel & gear",
      selected: false,
    },
  ],
  ship_to: "Sam Rivera, 742 Evergreen St, Seattle WA",
  return_policy: "Free 30-day returns",
  promo_note: "Code SPRING15 applied (-$25.00)",
  savings_display: "Save $25",
  gift_note: "Gift note: Happy anniversary!",
  buy_then_ceiling: "$200.00 max",
  expired: false,
};

function startClient() {
  const fake = new FakeEngine();
  vi.stubGlobal("WebSocket", fake.WebSocket);
  const client = new EngineClient({
    address: async () => ({ url: "ws://engine.test/ws", token: "test" }),
  });
  client.start();
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return { fake, client, queries };
}

function makeApprovalCard(purchase: FinancePurchase, revision = 1): ApprovalCard {
  return {
    id: "apr-purchase-1",
    session_id: "session-buy-1",
    kind: "finance.buy",
    account: "Northwind Supply",
    summary: "Buy Fellow Stagg Kettle ($165.00)",
    heading: "Buy Fellow Stagg Kettle",
    status: "pending",
    lifecycle: { status: "pending" },
    edited: false,
    content_revision: revision,
    body: { kind: "finance.buy", purchase },
    proposed_at: 1_791_558_000,
    click_only: false,
    yes_word: "Buy now",
    place: "approvals",
    category: "save",
  };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("FinanceCard multi-wallet switcher and purchase details", () => {
  it("switches wallets via approval.select_wallet and increments expected revision", async () => {
    const user = userEvent.setup();
    const { fake, client, queries } = startClient();
    const calls: ApprovalSelectWalletParams[] = [];

    fake.handlers["approval.select_wallet"] = (params, { answer }) => {
      const payload = params as ApprovalSelectWalletParams;
      calls.push(payload);
      const revision = payload.expected_revision ?? 1;
      const nextPurchase: FinancePurchase = {
        ...BASE_PURCHASE,
        card: payload.wallet_id === "shop-pay" ? "Shop Pay · Visa 4242" : "Ramp ·· 8810",
        wallet_options: (BASE_PURCHASE.wallet_options ?? []).map((opt) => ({
          ...opt,
          selected: opt.id === payload.wallet_id,
        })),
      };
      answer({ card: makeApprovalCard(nextPurchase, revision + 1) });
    };

    try {
      const { container } = render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <PictureContext value={NO_PICTURE}>
              <PurchaseShown
                cardId="apr-purchase-1"
                purchase={BASE_PURCHASE}
                paid={false}
                revision={4}
              />
            </PictureContext>
          </EngineContext>
        </QueryClientProvider>,
      );

      expect(screen.getByText("Sam Rivera, 742 Evergreen St, Seattle WA")).toBeTruthy();
      expect(screen.getByText("Free 30-day returns")).toBeTruthy();
      expect(screen.getByText("Code SPRING15 applied (-$25.00)")).toBeTruthy();
      expect(screen.getByText("Gift note: Happy anniversary!")).toBeTruthy();
      expect(screen.getByText("$200.00 max")).toBeTruthy();
      expect(container).toHaveTextContent("$25 to save");
      expect(container.querySelector(".bg-save")).not.toBeNull();

      const walletGroup = screen.getByRole("group", { name: "Pay with" });
      const shopPayBtn = within(walletGroup).getByRole("button", { name: /Shop Pay/i });
      expect(shopPayBtn.getAttribute("aria-pressed")).toBe("false");

      await user.click(shopPayBtn);
      await waitFor(() => expect(calls).toHaveLength(1));
      expect(calls[0]).toMatchObject({
        approval_id: "apr-purchase-1",
        wallet_id: "shop-pay",
        expected_revision: 4,
      });
      expect(screen.getByText("Shop Pay · Visa 4242")).toBeTruthy();
      expect(
        within(walletGroup)
          .getByRole("button", { name: /Shop Pay/i })
          .getAttribute("aria-pressed"),
      ).toBe("true");

      await user.click(within(walletGroup).getByRole("button", { name: /Ramp/i }));
      await waitFor(() => expect(calls).toHaveLength(2));
      expect(calls[1]).toMatchObject({
        wallet_id: "ramp-corp",
        expected_revision: 5,
      });
    } finally {
      client.close();
    }
  });

  it("shows server errors inline when approval.select_wallet refuses", async () => {
    const user = userEvent.setup();
    const { fake, client, queries } = startClient();
    fake.handlers["approval.select_wallet"] = (_params, { refuse }) =>
      refuse({ code: -32000, message: "Card is temporarily locked." });

    try {
      render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <PictureContext value={NO_PICTURE}>
              <PurchaseShown cardId="apr-purchase-1" purchase={BASE_PURCHASE} paid={false} />
            </PictureContext>
          </EngineContext>
        </QueryClientProvider>,
      );

      await user.click(screen.getByRole("button", { name: /Ramp/i }));
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toContain("Card is temporarily locked.");
    } finally {
      client.close();
    }
  });

  it("renders expired badge, disables wallet switching, and triggers onReprice", async () => {
    const user = userEvent.setup();
    const { client, queries } = startClient();
    const repriceCalls: [string, string][] = [];
    const expiredPurchase: FinancePurchase = { ...BASE_PURCHASE, expired: true };

    try {
      render(
        <QueryClientProvider client={queries}>
          <EngineContext value={client}>
            <PictureContext value={NO_PICTURE}>
              <PurchaseShown
                cardId="apr-purchase-1"
                purchase={expiredPurchase}
                paid={false}
                onReprice={(merchant, item) => repriceCalls.push([merchant, item])}
              />
            </PictureContext>
          </EngineContext>
        </QueryClientProvider>,
      );

      const badge = screen.getByText("Expired after 24 hours").closest("[role='status']");
      expect(badge).not.toBeNull();
      expect(badge?.className).toContain("bg-paper-3");
      expect(badge?.className).toContain("text-ink");

      const walletGroup = screen.getByRole("group", { name: "Pay with" });
      for (const btn of within(walletGroup).getAllByRole("button")) {
        expect((btn as HTMLButtonElement).disabled).toBe(true);
      }

      await user.click(screen.getByRole("button", { name: "Check price again" }));
      expect(repriceCalls).toEqual([["Northwind Supply", "Fellow Stagg Kettle"]]);
    } finally {
      client.close();
    }
  });

  it("preserves legacy rendering inside ApprovalCardView when wallet_options is empty", async () => {
    const fake = new FakeEngine();
    const legacyPurchase: FinancePurchase = {
      provider: "link",
      app: "Link",
      merchant: "Northwind Supply",
      site: "https://northwind.example/socks",
      item: "Running socks",
      amount: { amount_minor: 2400, currency: "USD", display: "$24.00" },
      card: "Visa ending 4242",
      pay_with: ["Visa ending 4242"],
      lines: [
        { label: "Item", value: "Running socks" },
        { label: "Total", value: "$24.00" },
      ],
      status: null,
      test: false,
      outcome: null,
      confirmation: null,
      wallet_options: [],
      expired: false,
    };
    const opened = await openSessionPage(fake);
    await opened.user.type(opened.messageBox(), "Order running socks{Enter}");
    const run = await fake.nextRun();
    await engineDoes(() => {
      run.toolStart("call-1", "finance_buy", {});
      run.toolComplete("call-1", "finance_buy", true, "Proposed purchase.");
      run.proposeCard("call-1", {
        ...makeApprovalCard(legacyPurchase),
        session_id: run.sessionId,
      });
      run.complete("Ready for confirmation.");
    });

    expect(await screen.findByText("Visa ending 4242")).toBeTruthy();
    expect(screen.queryByRole("group", { name: "Pay with" })).toBeNull();
    expect(screen.queryByText(/Pay with/)).toBeNull();
  });
});
