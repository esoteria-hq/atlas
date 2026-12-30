// The Account's Plan in the window.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import type { AccountView, MeetingCaptureState, PlanView } from "../../src/contract/generated";
import type { AtlasBridge } from "../../src/preload/bridge";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { main, openMainWindow, settingsTo, signIn } from "./open-main-window";
import { wait } from "./open-session";

// Stripe's dates are Unix instants; in New York each falls after midnight UTC, so a UTC formatter
// prints the next day.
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
    until: Date.UTC(2026, 10, 18, 3, 5, 12) / 1000,
    since: Date.UTC(2026, 9, 18, 2, 5, 12) / 1000,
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
  const opened = await openMainWindow({
    engine,
    ...(platform !== undefined ? { platform } : {}),
    bridge: { account: account.bridge },
  });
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
    expect(section).toHaveTextContent("Free from esoteria.");
    expect(within(section).queryByRole("button")).not.toBeInTheDocument();
  });
});

const ACCOUNT: AccountView = {
  email: "name@company.com",
  signed_in_with: "google",
  devices: [],
  shared_key: false,
  mac_app: null,
};
const ENDED = plan({
  plan: "locked",
  kept_until: KEPT_UNTIL,
  ended_at: KEPT_UNTIL - 90 * 86_400,
});
const ENDED_TITLE = "Your plan ended on 17 October 2026";
const MAYBE_ANOTHER = /Your plan may be on the one the website uses\./;

describe("a signed-in user the Plan stops", () => {
  it.each<[typeof signIn.verdict, Partial<PlanView>]>([
    ["locked", { plan: "locked" }],
    ["no-plan", { plan: "no-plan", kind: null }],
    ["full", { plan: "full", kind: null }],
    ["setting-up", { plan: "setting-up" }],
  ])("on %s sees which account this is, and can sign out or check again", async (verdict, view) => {
    await openOn(verdict, new FakeAccount(ACCOUNT, plan(view)));

    expect(screen.getByText("name@company.com").parentElement).toHaveTextContent(
      "Signed in as name@company.com",
    );
    expect(screen.getByRole("button", { name: "Sign out" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Check again$/ })).toBeEnabled();
  });

  it("is told the website may be on another account, but not while Atlas is being built", async () => {
    await openOn("locked", new FakeAccount(ACCOUNT, ENDED));
    expect(screen.getByText(MAYBE_ANOTHER)).toBeVisible();

    signIn.verdict = "setting-up";
    await wait(6_000);

    expect(screen.getByRole("heading", { name: "Setting up your Atlas" })).toBeVisible();
    expect(screen.queryByText(MAYBE_ANOTHER)).not.toBeInTheDocument();
  });

  it("can sign out when who is signed in can't be read", async () => {
    const account = new FakeAccount(ACCOUNT, ENDED);
    account.accountFails = true;
    await openOn("locked", account);
    await wait(100);

    expect(screen.getByText("Atlas couldn't read which account this is.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeEnabled();
  });

  const signingOut = (signOut: () => Promise<void>, reopen = vi.fn(async () => undefined)) => ({
    check: () =>
      main.atlasReach.check(async () => ({ verdict: signIn.verdict, keyRefused: false })),
    start: async () => "cancelled" as const,
    cancel: async () => undefined,
    signOut,
    forget: vi.fn(async () => []),
    reopen,
  });

  async function openSigningOut(
    signOut: () => Promise<void>,
    meetings: Partial<AtlasBridge["meetings"]> = {},
  ) {
    vi.useFakeTimers();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "locked";
    const bridge = signingOut(signOut);
    await openMainWindow({
      engine,
      bridge: {
        account: new FakeAccount(ACCOUNT, ENDED).bridge,
        signIn: bridge,
        meetings: {
          state: async () => ({ state: "idle" }),
          start: async () => undefined,
          stop: async () => undefined,
          onState: () => () => undefined,
          ...meetings,
        },
      },
    });
    await wait(1_000);
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await wait(100);
    return { bridge, sure: screen.getByRole("dialog", { name: "Sign out of Atlas?" }) };
  }

  it("signs out by Atlas's one way out, and leaves the screen", async () => {
    const signOut = vi.fn(async () => {
      signIn.verdict = "not-set-up";
    });
    const { bridge, sure } = await openSigningOut(signOut);
    expect(sure).toHaveTextContent("Atlas signs out of name@company.com on this Mac.");
    expect(sure).not.toHaveTextContent(/recording/);

    fireEvent.click(within(sure).getByRole("button", { name: "Sign out" }));
    await wait(1_000);

    expect(signOut).toHaveBeenCalledTimes(1);
    expect(bridge.forget).toHaveBeenCalledTimes(1);
    expect(bridge.reopen).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("heading", { name: ENDED_TITLE })).not.toBeInTheDocument();
  });

  it("stays where it was, saying so, when the sign-out fails", async () => {
    const { bridge, sure } = await openSigningOut(async () => {
      throw new Error("The server answered 502.");
    });

    fireEvent.click(within(sure).getByRole("button", { name: "Sign out" }));
    await wait(1_000);

    expect(screen.getByText("Atlas could not sign you out. Nothing changed.")).toBeInTheDocument();
    expect(bridge.forget).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { name: ENDED_TITLE, hidden: true })).toBeInTheDocument();
  });

  it.each<[string, () => Promise<MeetingCaptureState>, string]>([
    [
      "waiting recordings",
      async () => ({ state: "idle", pending_uploads: 2 }),
      "2 meeting recordings on this Mac haven't reached Atlas, and can't while your plan is stopped. Signing out deletes them.",
    ],
    [
      "a meeting still recording",
      async () => ({ state: "recording", pending_uploads: 0 }),
      "1 meeting recording on this Mac hasn't reached Atlas, and can't while your plan is stopped. Signing out deletes it.",
    ],
    [
      "recordings it couldn't count",
      async () => {
        throw new Error("No answer.");
      },
      "Any meeting recording on this Mac that hasn't reached Atlas is deleted.",
    ],
  ])("warns before signing out over %s", async (_, state, words) => {
    const { sure } = await openSigningOut(async () => undefined, { state });

    expect(sure).toHaveTextContent(words);
  });
});

describe("checking the Plan again", () => {
  it("lets the user in once the Plan is back", async () => {
    const { engine } = await openOn("locked", new FakeAccount(ACCOUNT, ENDED));

    signIn.verdict = "signed-in";
    engine.refusing = false;
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(100);

    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeInTheDocument();
  });

  it("reads the Plan and the account from the server, not what was kept", async () => {
    const account = new FakeAccount(ACCOUNT, ENDED);
    await openOn("locked", account);
    account.plan = { ...ENDED, ended_at: Date.UTC(2026, 9, 20, 12) / 1000 };
    account.view = { ...ACCOUNT, email: "other@company.com" };

    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(100);

    expect(
      screen.getByRole("heading", { name: "Your plan ended on 20 October 2026" }),
    ).toBeVisible();
    expect(screen.getByText("other@company.com")).toBeVisible();
    expect(
      screen.getByText("Atlas checked, and this account's plan is still ended."),
    ).toBeVisible();
  });

  it("says when the check failed, and never turns into Start your Atlas", async () => {
    const account = new FakeAccount(ACCOUNT, ENDED);
    await openOn("locked", account);
    account.planFails = true;

    signIn.verdict = "unreachable";
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await wait(100);

    expect(
      screen.getByText(
        "Atlas couldn't be reached, so your plan wasn't checked. Try again in a moment.",
      ),
    ).toBeVisible();
    expect(screen.getByRole("heading", { name: ENDED_TITLE })).toBeVisible();

    await wait(25_000);

    expect(screen.getByRole("heading", { name: ENDED_TITLE })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Continue to payment" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeDisabled();
    expect(screen.getByText(/Signing out waits until it's back\./)).toBeVisible();
  });

  it("a Plan that ends while Atlas is open is read again, not shown from before it ended", async () => {
    vi.useFakeTimers();
    const account = new FakeAccount(ACCOUNT, plan());
    const engine = new FakeEngine();
    signIn.verdict = "signed-in";
    await openMainWindow({ engine, bridge: { account: account.bridge } });
    await wait(1_000);
    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeInTheDocument();

    account.plan = ENDED;
    signIn.verdict = "locked";
    engine.refusing = true;
    act(() => engine.drop());
    await wait(6_000);

    expect(screen.getByRole("heading", { name: ENDED_TITLE })).toBeVisible();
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

describe("a cancelled Plan", () => {});
