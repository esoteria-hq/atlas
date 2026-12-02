// Settings' Billing, as Claude's is: the Plan and its price, the next payment, the card and the
// newest invoices Stripe holds, and Stripe's own page opened at one step (change the card, see
// every invoice, cancel). And the Mac app offered on the website once one is published.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import type { AccountView, BillingView, PlanView } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo, signIn } from "./open-main-window";

// The Plan's dates are instants, not calendar days: Stripe's current_period_end and an invoice's
// created are Unix times, and the app prints each as the day it is where the user is (api/plan.ts
// dayOf). The zone is pinned to New York and each instant falls in the evening there, after
// midnight UTC, so a formatter that read them in UTC would print the next day and fail on every
// machine, not only on one behind UTC.
const ZONE = process.env.TZ;
beforeAll(() => {
  process.env.TZ = "America/New_York";
});
afterAll(() => {
  if (ZONE === undefined) delete process.env.TZ;
  else process.env.TZ = ZONE;
});

const PAID: PlanView = {
  plan: "ok",
  kind: "paid",
  until: Date.UTC(2026, 10, 20, 2, 41, 7) / 1000, // 19 November, 9:41 pm in New York
  since: Date.UTC(2026, 9, 20, 1, 41, 7) / 1000, // 19 October, 9:41 pm in New York
  kept_until: null,
  ended_at: null,
  renews: true,
  payment_failed: false,
  works_until: null,
  manage: "/plan",
  price: "$259 a month",
  can_pay: true,
};

const STRIPE: BillingView = {
  card: { brand: "visa", last4: "4242" },
  invoices: [
    {
      id: "in_9",
      at: Date.UTC(2026, 9, 20, 1, 41, 9) / 1000,
      amount: "$259.00",
      paid: true,
      url: "https://invoice.stripe.com/i/in_1",
    },
  ],
  can_manage: true,
  answered: true,
  card_box: false,
};

async function billingOf(account: FakeAccount, platform?: string, section = "Billing") {
  signIn.verdict = "signed-in";
  const opened = await openMainWindow({
    engine: new FakeEngine(),
    bridge: { account: account.bridge },
    platform,
  });
  return settingsTo(opened.user, section);
}

describe("Settings' Billing", () => {
  const PRIYA: AccountView = {
    email: "priya@acme.com",
    signed_in_with: "google",
    devices: [],
    shared_key: false,
    mac_app: null,
  };

  it("shows the Plan, when it renews and since when, who it's billed to, and the card", async () => {
    const billing = await billingOf(new FakeAccount(PRIYA, PAID, STRIPE));

    const plan = await within(billing).findByRole("region", { name: "Your plan" });
    expect(plan).toHaveTextContent("Atlas · $259 a month");
    expect(plan).toHaveTextContent("Renews on 19 November 2026");
    expect(within(plan).getByText("Active")).toBeVisible();
    expect(within(plan).getByText("Next charge").nextSibling).toHaveTextContent("19 November 2026");
    expect(within(plan).getByText("Paid since").nextSibling).toHaveTextContent("19 October 2026");
    expect(within(plan).getByText("Billed to").nextSibling).toHaveTextContent("priya@acme.com");
    expect(await within(billing).findByText("Visa ending 4242")).toBeVisible();
  });

  it("lists the invoices, each with View opening Stripe's page for it", async () => {
    const billing = await billingOf(new FakeAccount(PRIYA, PAID, STRIPE));

    const invoices = await within(billing).findByRole("table", { name: "Invoices" });
    const row = within(invoices).getByRole("row", { name: /19 October 2026/ });
    expect(row).toHaveTextContent("19 October 2026");
    expect(row).toHaveTextContent("$259.00");
    expect(row).toHaveTextContent("Paid");
    expect(within(row).getByRole("link", { name: "View" })).toHaveAttribute(
      "href",
      "https://invoice.stripe.com/i/in_1",
    );
  });

  it("cancels on Atlas's own screen, with the rep's reason, and says until when", async () => {
    const account = new FakeAccount(PRIYA, PAID, STRIPE);
    const billing = await billingOf(account);

    fireEvent.click(await within(billing).findByRole("button", { name: "Cancel plan" }));
    const sure = await screen.findByRole("alertdialog", { name: "Cancel your plan?" });
    expect(sure).toHaveTextContent("Atlas keeps working until 19 November 2026");
    fireEvent.click(within(sure).getByRole("button", { name: "Too expensive" }));
    fireEvent.click(within(sure).getByRole("button", { name: "Cancel plan" }));

    expect(
      await within(billing).findByText("Cancelled. Atlas stays on until 19 November 2026."),
    ).toBeVisible();
    expect(account.cancelled).toEqual(["too_expensive"]);
    expect(account.billingOpened).toEqual([]);
    expect(within(billing).queryByRole("button", { name: "Cancel plan" })).toBeNull();
  });

  it("keeps the Plan when the rep changes their mind on the confirm screen", async () => {
    const account = new FakeAccount(PRIYA, PAID, STRIPE);
    const billing = await billingOf(account);

    fireEvent.click(await within(billing).findByRole("button", { name: "Cancel plan" }));
    const sure = await screen.findByRole("alertdialog", { name: "Cancel your plan?" });
    fireEvent.click(within(sure).getByRole("button", { name: "Keep my plan" }));

    expect(account.cancelled).toEqual([]);
  });

  it("a cancelled Plan says until when, and Keep my plan undoes it in Atlas", async () => {
    const account = new FakeAccount(PRIYA, { ...PAID, renews: false }, STRIPE);
    const billing = await billingOf(account);

    expect(
      await within(billing).findByText("Cancelled. Atlas stays on until 19 November 2026."),
    ).toBeVisible();
    expect(within(billing).getByText("Next charge").nextSibling).toHaveTextContent("None");
    fireEvent.click(within(billing).getByRole("button", { name: "Keep my plan" }));

    expect(await within(billing).findByText("Renews on 19 November 2026")).toBeVisible();
    expect(account.kept).toBe(1);
    expect(account.billingOpened).toEqual([]);
  });

  it("says what Stripe refused when a cancel doesn't go through", async () => {
    const account = new FakeAccount(PRIYA, PAID, STRIPE);
    account.refusal = "Stripe couldn't change your plan. Try again.";
    const billing = await billingOf(account);

    fireEvent.click(await within(billing).findByRole("button", { name: "Cancel plan" }));
    const sure = await screen.findByRole("alertdialog", { name: "Cancel your plan?" });
    fireEvent.click(within(sure).getByRole("button", { name: "Cancel plan" }));

    expect(await screen.findByText("Stripe couldn't change your plan. Try again.")).toBeVisible();
    expect(within(billing).getByText("Renews on 19 November 2026")).toBeVisible();
  });

  it("a failed payment puts a banner on top with the card to update", async () => {
    const account = new FakeAccount(
      PRIYA,
      { ...PAID, payment_failed: true, works_until: Date.UTC(2026, 10, 23, 2, 41, 7) / 1000 },
      STRIPE,
    );
    const billing = await billingOf(account);

    const banner = await within(billing).findByRole("alert");
    expect(banner).toHaveTextContent(
      "Your last payment didn't go through. Atlas keeps working until 22 November 2026",
    );
    expect(within(billing).getByText("Payment failed")).toBeVisible();
    fireEvent.click(within(banner).getByRole("button", { name: "Update card" }));
    expect(account.billingOpened).toEqual(["card"]);
  });

  it("Update opens the card step", async () => {
    const account = new FakeAccount(PRIYA, PAID, STRIPE);
    const billing = await billingOf(account);

    fireEvent.click(await within(billing).findByRole("button", { name: "Update card" }));

    expect(account.billingOpened).toEqual(["card"]);
  });

  it("changes the card in Stripe's box on Atlas's page, where the website has one", async () => {
    const account = new FakeAccount(PRIYA, PAID, { ...STRIPE, card_box: true });
    account.box = { opened: 0, saved: 0, refusal: null };
    const billing = await billingOf(account, "web");

    fireEvent.click(await within(billing).findByRole("button", { name: "Update card" }));
    const sheet = await screen.findByRole("dialog", { name: "Update your card" });
    expect(await within(sheet).findByRole("textbox", { name: "Card number" })).toBeVisible();
    fireEvent.click(within(sheet).getByRole("button", { name: "Save card" }));

    expect(await within(billing).findByText("Mastercard ending 4444")).toBeVisible();
    expect(account.box.saved).toBe(1);
    expect(account.billingOpened).toEqual([]);
  });

  it("says in the box what Stripe refused about the card", async () => {
    const account = new FakeAccount(PRIYA, PAID, { ...STRIPE, card_box: true });
    account.box = { opened: 0, saved: 0, refusal: "Your card was declined." };
    const billing = await billingOf(account, "web");

    fireEvent.click(await within(billing).findByRole("button", { name: "Update card" }));
    const sheet = await screen.findByRole("dialog", { name: "Update your card" });
    fireEvent.click(await within(sheet).findByRole("button", { name: "Save card" }));

    expect(await within(sheet).findByText("Your card was declined.")).toBeVisible();
  });

  it("opens the card box by itself when the Mac app sent the rep to it", async () => {
    history.replaceState(null, "", "/?card=1");
    const account = new FakeAccount(PRIYA, PAID, { ...STRIPE, card_box: true });
    account.box = { opened: 0, saved: 0, refusal: null };
    signIn.verdict = "signed-in";
    const opened = await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
      platform: "web",
    });
    // The Mac app opens the website at `/?card=1#billing`, which opens Billing.
    await settingsTo(opened.user, "Billing");

    expect(await screen.findByRole("dialog", { name: "Update your card" })).toBeVisible();
    expect(location.search).toBe("");
  });

  it("says when Stripe couldn't be read", async () => {
    const account = new FakeAccount(PRIYA, PAID, {
      card: null,
      invoices: [],
      can_manage: true,
      answered: false,
      card_box: false,
    });
    const billing = await billingOf(account);

    expect(await within(billing).findByText("Stripe couldn't be reached just now.")).toBeVisible();
  });

  it("a Free plan has nothing at Stripe, so no card, invoices or Cancel", async () => {
    const free = { ...PAID, kind: "free" as const, until: null, renews: false };
    const billing = await billingOf(
      new FakeAccount(null, free, {
        card: null,
        invoices: [],
        can_manage: false,
        answered: true,
        card_box: false,
      }),
    );

    expect(await within(billing).findByText("Free from Esoteria.")).toBeVisible();
    expect(within(billing).queryByRole("button")).toBeNull();
  });

  it("with no gateway to ask (development), shows no Plan or Stripe rows", async () => {
    const billing = await billingOf(new FakeAccount(null, null, null));

    expect(within(billing).queryByRole("region", { name: "Your plan" })).toBeNull();
    expect(within(billing).queryByRole("button", { name: "Update card" })).toBeNull();
  });

  it("Delete my account opens the Plan's page at its delete form", async () => {
    const account = new FakeAccount(PRIYA, PAID, STRIPE);
    const section = await billingOf(account, undefined, "Account");

    fireEvent.click(await within(section).findByRole("button", { name: "Delete my account" }));

    expect(account.plansAsked).toEqual(["delete"]);
  });

  it("holds the Atlas balance under the Plan, which no longer sits under Account", async () => {
    const billing = await billingOf(new FakeAccount(null, PAID, STRIPE));

    const balance = await within(billing).findByRole("region", { name: "Atlas balance" });
    const plan = within(billing).getByRole("region", { name: "Your plan" });
    expect(plan.compareDocumentPosition(balance) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const history = within(billing).getByRole("region", { name: "History" });
    expect(
      balance.compareDocumentPosition(history) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(history).toHaveTextContent("+$1,000.00");
  });
});

describe("the Mac app on the website", () => {
  const VIEW: AccountView = {
    email: "priya@acme.com",
    signed_in_with: "google",
    devices: [],
    shared_key: false,
    mac_app: "/download",
  };

  it("is offered once one is published", async () => {
    await billingOf(new FakeAccount(VIEW, PAID, STRIPE), "web", "Account");

    const account = screen.getByRole("region", { name: "Account" });
    expect(await within(account).findByRole("link", { name: "Get the Mac app" })).toHaveAttribute(
      "href",
      "/download",
    );
  });

  it("isn't offered before one is published", async () => {
    await billingOf(new FakeAccount({ ...VIEW, mac_app: null }, PAID, STRIPE), "web", "Account");
    expect(screen.queryByRole("link", { name: "Get the Mac app" })).toBeNull();
  });

  it("isn't offered to a rep who already has the Mac app signed in", async () => {
    const withMac: AccountView = {
      ...VIEW,
      devices: [
        {
          id: "dev_0123456789abcdef",
          kind: "desktop",
          label: "Priya's MacBook",
          signed_in_at: 1,
          last_seen: 2,
          here: false,
        },
      ],
    };
    await billingOf(new FakeAccount(withMac, PAID, STRIPE), "web", "Account");
    await screen.findByRole("region", { name: "Account" });

    expect(screen.queryByRole("link", { name: "Get the Mac app" })).toBeNull();
    expect(screen.queryByRole("status", { name: "Get the Mac app" })).toBeNull();
  });

  it("isn't offered inside the Mac app itself", async () => {
    await billingOf(new FakeAccount(VIEW, PAID, STRIPE), undefined, "Account");
    expect(screen.queryByRole("link", { name: "Get the Mac app" })).toBeNull();
  });
});

describe("back from Stripe", () => {
  it("the window opens on Settings' Billing", async () => {
    signIn.verdict = "signed-in";
    let asked = false;
    await openMainWindow({
      engine: new FakeEngine(),
      bridge: {
        account: new FakeAccount(null, PAID, STRIPE).bridge,
        mainWindow: {
          takeNavigation: async () => {
            if (asked) return null;
            asked = true;
            return { section: "settings", tab: "billing" };
          },
          onNavigate: () => () => undefined,
          isFullScreen: async () => false,
          onFullScreen: () => () => undefined,
          isShown: async () => true,
          onShown: () => () => undefined,
        },
      },
    });

    expect(await screen.findByRole("region", { name: "Billing" })).toBeVisible();
    expect(screen.getByRole("navigation", { name: "Settings" })).toBeInTheDocument();
  });
});

describe("Home's Mac app line on the website", () => {
  const VIEW: AccountView = {
    email: "priya@acme.com",
    signed_in_with: "google",
    devices: [],
    shared_key: false,
    mac_app: "/download",
  };

  it("offers the Mac app once one is published, until it's put away", async () => {
    signIn.verdict = "signed-in";
    const account = new FakeAccount(VIEW, PAID, STRIPE);
    await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
      platform: "web",
    });

    const line = await screen.findByRole("status", { name: "Get the Mac app" });
    expect(within(line).getByRole("link", { name: "Download for Mac" })).toHaveAttribute(
      "href",
      "/download",
    );
    fireEvent.click(within(line).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("status", { name: "Get the Mac app" })).toBeNull();

    cleanup();
    await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
      platform: "web",
    });
    await screen.findByRole("navigation", { name: "Atlas" });
    expect(screen.queryByRole("status", { name: "Get the Mac app" })).toBeNull();
  });
});
