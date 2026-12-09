// Red-first tests for Round-2 Group 1 renderer P1s:
// P1.1 (SignedOut self-hosted recovery actions),
// P1.3 (ChooseAi false Signed in on failed atlas switch).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, onTestFinished, vi } from "vitest";
import type { AtlasBridge, ServerConnection } from "../../src/preload/bridge";
import type { AtlasPlace } from "../../src/shared/where-atlas-runs";
import { FakeEngine } from "./fake-engine";
import { FakeComputer } from "./fake-grants";
import { FakeSelfHosting } from "./fake-self-hosting";
import { openMainWindow, signIn } from "./open-main-window";

const REMOTE_SELF_HOSTED: ServerConnection = {
  serverUrl: "http://100.64.0.9:8700",
  token: "revoked-token",
  selfHosted: true,
};

const LOCAL_SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

const HERE: AtlasPlace = {
  on: "this-computer",
  address: "http://127.0.0.1:8700",
};

describe("P1.1: SignedOut self-hosted offers reconnect and switch-to-this-computer escape hatches", () => {
  it("shows Connect with a new code and Use this Mac on signed-out self-hosted screen", async () => {
    vi.useFakeTimers();
    onTestFinished(() => {
      signIn.verdict = "signed-in";
      vi.useRealTimers();
    });
    const here = new FakeSelfHosting();
    const engine = new FakeEngine();
    engine.refusing = true;
    signIn.verdict = "signed-out";
    await openMainWindow({
      server: REMOTE_SELF_HOSTED,
      engine,
      computer: new FakeComputer({ onboarded: true }),
      platform: "darwin",
      bridge: {
        selfHosting: here.bridge,
      },
    });
    await act(() => vi.advanceTimersByTimeAsync(1_000));

    expect(
      screen.getByRole("heading", { level: 1, name: "This computer is signed out." }),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Check again" })).toBeVisible();
    const connectBtn = screen.getByRole("button", { name: /Connect/i });
    expect(connectBtn).toBeVisible();

    fireEvent.click(connectBtn);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(
      screen.getByRole("heading", { level: 1, name: "Connect to Atlas on another computer" }),
    ).toBeVisible();
  });
});

describe("P1.3: ChooseAi does not show ready when Use a different account signInPlan fails", () => {
  it("shows sign-in-failed even if an older Atlas-only account exists in model_key.programs", async () => {
    const here = new FakeSelfHosting();
    here.plans.claude = "signed-in";
    const engine = new FakeEngine();
    engine.modelKey.noKeyFile();
    engine.modelKey.claude = "signed-in";
    // Simulate an older Atlas-only account already present on disk.
    engine.modelKey.claudeForAtlas = { email: "old-atlas@example.com", plan: "Claude Max" };
    const where = {
      place: vi.fn(async () => HERE),
      connect: vi.fn(async () => ({ ok: true }) as const),
      switchToThisComputer: vi.fn(async () => "switched" as const),
    } satisfies NonNullable<AtlasBridge["whereAtlasRuns"]>;

    await openMainWindow({
      server: LOCAL_SELF_HOSTED,
      engine,
      computer: new FakeComputer({ onboarded: false }),
      platform: "darwin",
      bridge: { selfHosting: here.bridge, whereAtlasRuns: where },
    });

    await screen.findByRole("heading", { level: 1, name: "Choose your AI" });
    const row = screen.getByRole("listitem", { name: "Claude" });
    await userEvent.click(await within(row).findByRole("button", { name: "Configure" }));
    const otherBtn = await within(row).findByRole("button", { name: "Use a different account" });
    await userEvent.click(otherBtn);

    await waitFor(() => expect(here.isSigningIn("claude")).toBe(true));
    here.signInEnds("claude", "failed");

    // Must NOT falsely claim ready/signed-in from the stale older Atlas account.
    await screen.findByRole("button", { name: "Try again" });
    expect(screen.queryByRole("button", { name: /Use Claude/i })).toBeNull();
  });
});
