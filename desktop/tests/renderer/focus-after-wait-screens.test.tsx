// Focus after a wait, group (c): a takeover (Welcome, Signed out, the Plan's screen) puts focus on
// its first key once, when the screen shows, never again when its keys are drawn anew after a
// press or a read lands (A-HELD-3 (4) (c)). Return on a key focused that way would press it.
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { PlanView } from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, signIn } from "./open-main-window";

afterEach(() => vi.useRealTimers());

it("Welcome focuses Continue with Google as it shows, and not again when its keys come back after a sign-in that failed", async () => {
  await openMainWindow({ server: null });
  const google = await screen.findByRole("button", { name: "Continue with Google" });
  expect(google).toHaveFocus();
  window.atlas.signIn = { ...window.atlas.signIn, start: async () => "failed" };
  const microsoft = screen.getByRole("button", { name: "Continue with Microsoft" });
  act(() => microsoft.focus());
  await act(async () => fireEvent.click(microsoft));
  // The keys are drawn anew under the failure's line.
  const again = await screen.findByRole("button", { name: "Continue with Google" });
  expect(again).not.toBe(google);
  expect(again).not.toHaveFocus();
});

it("Signed out focuses Sign in as it shows, and not again when its keys come back after Check again", async () => {
  vi.useFakeTimers();
  const engine = new FakeEngine();
  engine.refusing = true;
  signIn.verdict = "signed-out";
  await openMainWindow({ engine });
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  const first = screen.getByRole("button", { name: "Sign in" });
  expect(first).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  const again = screen.getByRole("button", { name: "Sign in" });
  expect(again).not.toBe(first);
  expect(again).not.toHaveFocus();
});

const PLAN: PlanView = {
  plan: "full",
  kind: null,
  until: null,
  since: null,
  kept_until: null,
  ended_at: null,
  renews: false,
  payment_failed: false,
  works_until: null,
  manage: "/plan",
  price: "$259 a month",
  can_pay: true,
};

it("the Plan's screen focuses its key as it shows, and not again when the key comes back after a read", async () => {
  vi.useFakeTimers();
  const engine = new FakeEngine();
  engine.refusing = true;
  signIn.verdict = "full";
  await openMainWindow({ engine, bridge: { account: new FakeAccount(null, PLAN).bridge } });
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  const first = screen.getByRole("button", { name: "See your plan" });
  expect(first).toHaveFocus();
  // Checked again, the server says it is setting up (no key), then full again: the key is drawn
  // anew when that read lands.
  signIn.verdict = "setting-up";
  fireEvent.click(screen.getByRole("button", { name: "Check again" }));
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(screen.queryByRole("button", { name: "See your plan" })).toBeNull();
  signIn.verdict = "full";
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  const again = screen.getByRole("button", { name: "See your plan" });
  expect(again).not.toBe(first);
  expect(again).not.toHaveFocus();
});
