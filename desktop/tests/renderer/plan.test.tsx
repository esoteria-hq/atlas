// The Account's Plan in the window: when the server says signed in but the Plan stops Atlas, the
// Plan's screen takes the window (Start your plan, Setting up, at capacity, ended) and opens
// Atlas by itself once it works; a renewal whose payment failed shows a line over a working Atlas;
// and Settings shows the Plan with its page a button away.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import type { PlanView } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, settingsTo, signIn } from "./open-main-window";

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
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

const KEPT_UNTIL = Date.UTC(2027, 0, 15, 12) / 1000;

function plan(view: Partial<PlanView> = {}): PlanView {
  return {
    plan: "ok",
    kind: "paid",
    until: Date.UTC(2026, 10, 18, 3, 5, 12) / 1000, // 17 November, 10:05 pm in New York
    since: Date.UTC(2026, 9, 18, 2, 5, 12) / 1000, // 17 October, 10:05 pm in New York
    kept_until: null,
    ended_at: null,
    renews: true,
    payment_failed: false,
    works_until: null,
    manage: "/plan",
    price: "$259 a month",
    can_pay: true,
    ...view,
  };
}

async function openOn(verdict: typeof signIn.verdict, account: FakeAccount, platform?: string) {
  vi.useFakeTimers();
  const engine = new FakeEngine();
  engine.refusing = true;
  signIn.verdict = verdict;
  const opened = await openMainWindow({ engine, platform, bridge: { account: account.bridge } });
  await wait(1_000);
  return { ...opened, engine };
}

describe("the Account's Plan", () => {
  it("with no Plan, Start your Atlas shows the price and goes on to payment", async () => {
    const account = new FakeAccount(null, plan({ plan: "no-plan", kind: null, until: null }));
    await openOn("no-plan", account);

    expect(screen.getByRole("heading", { name: "Start your Atlas" })).toBeVisible();
    expect(screen.queryByRole("navigation", { name: "Atlas" })).not.toBeInTheDocument();
    expect(screen.getByText("$259 a month")).toBeVisible();
    expect(screen.getByText("One plan with everything. Cancel any time.")).toBeVisible();
    const gives = within(screen.getByRole("list", { name: "What you get" })).getAllByRole(
      "listitem",
    );
    expect(gives.map((line) => line.textContent)).toEqual([
      "Your own private Atlas, working through your mail, calendar and apps",
      "Atlas in your browser and the app on your Mac",
      "Nothing goes out unless you ask or your rules allow it",
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));

    expect(account.plansStarted).toBe(1);
  });

  it("on a PC, Start your Atlas offers the app on this PC, not a Mac's", async () => {
    const account = new FakeAccount(null, plan({ plan: "no-plan", kind: null, until: null }));
    await openOn("no-plan", account, "win32");

    expect(
      within(screen.getByRole("list", { name: "What you get" })).getByText(
        "Atlas in your browser and the app on your PC",
      ),
    ).toBeVisible();
  });

  it("Start your Atlas checks again for someone who already paid, and opens Atlas", async () => {
    const account = new FakeAccount(null, plan({ plan: "no-plan", kind: null, until: null }));
    const { engine } = await openOn("no-plan", account);
    expect(screen.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    fireEvent.click(screen.getByRole("button", { name: "Already paid? Check again" }));
    await wait(100);

    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
  });

  it("with no Plan and no way to pay yet, says so instead of a dead button", async () => {
    const account = new FakeAccount(
      null,
      plan({ plan: "no-plan", kind: null, until: null, price: null, can_pay: false }),
    );
    await openOn("no-plan", account);

    expect(screen.getByText("Paying for Atlas isn't set up yet.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Continue to payment" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check again" })).toBeVisible();
  });

  it("once the Plan works, Atlas opens by itself", async () => {
    const account = new FakeAccount(null, plan({ plan: "setting-up" }));
    const { engine } = await openOn("setting-up", account);
    expect(screen.getByRole("heading", { name: "Setting up your Atlas" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /plan/ })).not.toBeInTheDocument();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await wait(6_000);

    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
  });

  const steps = () =>
    within(screen.getByRole("list", { name: "Where you are" }))
      .getAllByRole("listitem")
      .map((line) => line.textContent);

  it("Setting up says what is done, what is happening and what comes next", async () => {
    await openOn("setting-up", new FakeAccount(null, plan({ plan: "setting-up" })));

    expect(
      screen.getByText("About a minute. Atlas opens by itself when it's ready."),
    ).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Setting up" })).toBeVisible();
    expect(steps()).toEqual(["Payment received", "Building your private Atlas"]);
    expect(screen.getByText("Building your private Atlas").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
  });

  it.each<[string, FakeAccount]>([
    ["a Free plan", new FakeAccount(null, plan({ plan: "setting-up", kind: "free" }))],
    ["a Plan not read yet", new FakeAccount(null, null)],
  ])("Setting up claims no payment for %s", async (_, account) => {
    await openOn("setting-up", account);

    expect(screen.getByRole("heading", { name: "Setting up your Atlas" })).toBeVisible();
    expect(steps()).toEqual(["Building your private Atlas"]);
  });

  it("a Plan that ended says until when its data is kept, and restarts on its page", async () => {
    const account = new FakeAccount(
      null,
      plan({ plan: "locked", kept_until: KEPT_UNTIL, ended_at: KEPT_UNTIL - 90 * 86_400 }),
    );
    await openOn("locked", account);

    expect(
      screen.getByRole("heading", { name: "Your plan ended on 17 October 2026" }),
    ).toBeVisible();
    expect(screen.getByText(/Your data is kept until 15 January 2027/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Restart your plan" }));
    expect(account.plansOpened).toBe(1);
  });

  it("a full server says nothing was charged", async () => {
    await openOn("full", new FakeAccount(null, plan({ plan: "full", kind: null })));

    expect(screen.getByRole("heading", { name: "Atlas is at capacity" })).toBeVisible();
    expect(screen.getByText(/nothing has been charged/)).toBeVisible();
  });

  it("a renewal whose payment failed shows a line over a working Atlas", async () => {
    const account = new FakeAccount(null, plan({ payment_failed: true }));
    signIn.verdict = "signed-in";
    await openMainWindow({ engine: new FakeEngine(), bridge: { account: account.bridge } });

    const line = await screen.findByRole("status", { name: "Payment failed" });
    expect(line).toHaveTextContent("Your payment didn't go through.");
    fireEvent.click(within(line).getByRole("button", { name: "Update card" }));
    expect(await screen.findByRole("region", { name: "Billing" })).toBeVisible();
  });

  it("Settings' Billing shows a Free plan with nothing to manage", async () => {
    const account = new FakeAccount(null, plan({ kind: "free", until: null }));
    signIn.verdict = "signed-in";
    const opened = await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
    });
    await settingsTo(opened.user, "Billing");

    const section = await screen.findByRole("region", { name: "Your plan" });
    expect(section).toHaveTextContent("Free from Esoteria.");
    expect(within(section).queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("a price Stripe hasn't given yet", () => {
  it("still offers Continue to payment where paying is set up, without a price", async () => {
    const account = new FakeAccount(
      null,
      plan({ plan: "no-plan", kind: null, until: null, price: null, can_pay: true }),
    );
    await openOn("no-plan", account);

    expect(screen.queryByText("Paying for Atlas isn't set up yet.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Continue to payment" }));
    expect(account.plansStarted).toBe(1);
  });
});

describe("a cancelled Plan", () => {
  it("Settings says it won't renew", async () => {
    const account = new FakeAccount(null, plan({ renews: false }));
    signIn.verdict = "signed-in";
    const opened = await openMainWindow({
      engine: new FakeEngine(),
      bridge: { account: account.bridge },
    });
    await settingsTo(opened.user, "Billing");

    const section = await screen.findByRole("region", { name: "Your plan" });
    expect(section).toHaveTextContent("Cancelled. Atlas stays on until 17 November 2026.");
  });
});
