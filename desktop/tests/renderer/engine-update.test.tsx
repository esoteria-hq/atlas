// Updating a Self-hosted Atlas after the desktop app updated stays quiet in the rail and top bar,
// never locking the window under a full-screen hold.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, renderHook, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { type ApprovalCard, RPC_ERROR_CODES } from "../../src/contract/generated";
import type { ServerConnection, UpdateState } from "../../src/preload/bridge";
import {
  type SocketConnectionState,
  EngineError,
  type EngineClient,
} from "../../src/shared/engine-client";
import { OFFLINE_AFTER_MS, SAY_OUT_OF_REACH_MS } from "../../src/shared/reach";
import type { ReleaseNotes } from "../../src/shared/release-notes";
import type { EngineUpdate } from "../../src/shared/self-hosting";
import { PICTURE_KEY } from "../../src/renderer/api/finance-picture";
import { forgetAbsent, readServed } from "../../src/renderer/app/make/served";
import { useEngineUpgradeSync } from "../../src/renderer/app/shell/engine-refresh";
import { SHOW_ENGINE_UPDATING_AFTER_MS } from "../../src/renderer/app/shell/use-update";
import { readUpdateCard } from "../../src/renderer/store/update-card";
import { eventually } from "./eventually";
import { FakeEngine } from "./fake-engine";
import { FakeSelfHosting } from "./fake-self-hosting";
import { FakeUpdates, NO_UPDATER } from "./fake-settings";
import {
  composeSocket,
  engineStart,
  openMainWindow,
  railTo,
  settle,
  signIn,
  userOnTheClock,
} from "./open-main-window";

const SELF_HOSTED: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "engine-token",
  selfHosted: true,
};

const NOTES: ReleaseNotes = {
  new: [{ name: "Faster updates", sentence: "Updates finish in the background." }],
  fixed: [],
  moreFixes: 0,
};

const ARRIVED: UpdateState = {
  ...NO_UPDATER,
  checks: true,
  canUpdate: true,
  current: "0.1.10",
  latest: "0.1.10",
  justUpdated: true,
  currentNotes: NOTES,
};

afterEach(() => {
  signIn.verdict = "signed-in";
  engineStart.cantStart = null;
  forgetAbsent();
  vi.useRealTimers();
});

async function openOnThisMac({
  fake = new FakeSelfHosting(),
  platform = "darwin",
  updates,
  engine,
}: {
  fake?: FakeSelfHosting;
  platform?: string;
  updates?: FakeUpdates;
  engine?: FakeEngine;
} = {}) {
  const page = await openMainWindow({
    server: SELF_HOSTED,
    platform,
    ...(engine ? { engine } : {}),
    bridge: { ...(updates ? updates.bridge : {}), selfHosting: fake.bridge },
  });
  await screen.findByRole("navigation", { name: "Atlas" });
  return { ...page, fake };
}

const tell = async (fake: FakeSelfHosting, state: EngineUpdate) => {
  await act(async () => {
    fake.updates(state);
    if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
    else await new Promise((resolve) => setTimeout(resolve, 0));
  });
};

const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const railCard = (name: string | RegExp) => within(rail()).findByRole("region", { name });
const noRailCard = () => expect(rail().querySelector("[data-update-card]")).toBeNull();
const takeover = () => screen.queryByRole("alertdialog");
const shellNotInert = () => {
  expect(rail().closest("[inert]")).toBeNull();
  expect(screen.getByRole("main").closest("[inert]")).toBeNull();
};
const failureBanner = () => screen.getByRole("alert", { name: "Atlas update failed" });
const queryFailureBanner = () => screen.queryByRole("alert", { name: "Atlas update failed" });

describe("updating Atlas on this Mac after the app updated", () => {
  it("waiting shows a quiet rail card and leaves navigation interactive with no takeover", async () => {
    const { fake, user } = await openOnThisMac();
    expect(takeover()).toBeNull();

    await tell(fake, { phase: "waiting", to: "0.1.10" });
    expect(takeover()).toBeNull();
    shellNotInert();

    const card = await railCard("Finishing Atlas 0.1.10");
    expect(within(card).getByText("Waiting until your current work finishes.")).toBeInTheDocument();

    await railTo(user, "Needs you");
    expect(screen.getByRole("navigation", { name: "Atlas" })).toBeVisible();
  });

  it("fast (<2s) running -> updated never shows a takeover or card flash, then shows arrived", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const updates = new FakeUpdates(ARRIVED);
    const { fake } = await openOnThisMac({ updates });

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    expect(takeover()).toBeNull();
    shellNotInert();

    await advance(SHOW_ENGINE_UPDATING_AFTER_MS - 500);
    noRailCard();

    await tell(fake, { phase: "updated", to: "0.1.10" });
    expect(await railCard("You're on Atlas 0.1.10")).toBeInTheDocument();
  });

  it("slow (>2s) running shows a quiet rail card with step text, keeps shell interactive, and holds arrived until updated", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const updates = new FakeUpdates(ARRIVED);
    const { fake } = await openOnThisMac({ updates });
    const user = userOnTheClock();

    await tell(fake, { phase: "running", to: "0.1.10", step: "packages" });
    expect(takeover()).toBeNull();
    shellNotInert();
    noRailCard();

    await advance(SHOW_ENGINE_UPDATING_AFTER_MS + 50);
    const card = await railCard("Finishing Atlas 0.1.10");
    expect(within(card).getByRole("progressbar", { name: "Update" })).toBeInTheDocument();
    expect(within(card).getByText("Preparing update…")).toBeInTheDocument();
    expect(within(rail()).queryByRole("region", { name: /You're on/ })).toBeNull();

    await railTo(user, "Needs you");
    expect(takeover()).toBeNull();

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    expect(within(card).getByText("Restarting engine…")).toBeInTheDocument();

    await tell(fake, { phase: "updated", to: "0.1.10" });
    expect(await railCard("You're on Atlas 0.1.10")).toBeInTheDocument();
  });

  it("during a running drop past 2s, TopBar says Updating Atlas, CantStartLine stays hidden, and Atlas is back toast is suppressed", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const { fake } = await openOnThisMac({ engine });
    await settle();

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    engineStart.cantStart = { said: "Vault key missing", at: Date.now() + 1_000 };
    await act(async () => engine.drop());

    await advance(SAY_OUT_OF_REACH_MS + 50);
    expect(screen.getByRole("status", { name: "Updating Atlas" })).toHaveTextContent(
      "Updating Atlas on this Mac…",
    );
    expect(screen.queryByRole("status", { name: "Reconnecting" })).toBeNull();
    expect(screen.queryByRole("status", { name: "Atlas didn't start" })).toBeNull();

    await advance(OFFLINE_AFTER_MS + 2_000);
    expect(screen.getByRole("status", { name: "Updating Atlas" })).toHaveTextContent(
      "Updating Atlas on this Mac…",
    );
    expect(screen.queryByRole("status", { name: "Atlas didn't start" })).toBeNull();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await tell(fake, { phase: "updated", to: "0.1.10" });
    await advance(3_000);

    expect(screen.queryByRole("status", { name: "Updating Atlas" })).toBeNull();
    expect(screen.queryByText("Atlas is back.")).toBeNull();
  });

  it("checking holds back arrived without burning localStorage, then shows arrived after none or updated", async () => {
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "checking" });
    const updates = new FakeUpdates(ARRIVED);
    await openOnThisMac({ fake, updates });

    noRailCard();
    expect(readUpdateCard().arrived).toBeNull();

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    noRailCard();
    expect(readUpdateCard().arrived).toBeNull();

    await tell(fake, { phase: "updated", to: "0.1.10" });
    expect(await railCard("You're on Atlas 0.1.10")).toBeInTheDocument();
    expect(readUpdateCard().arrived).toBe("0.1.10");
  });

  it("updated while still offline keeps calm TopBar line and suppresses CantStartLine and Atlas is back toast on reconnect", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const { fake } = await openOnThisMac({ engine });
    await settle();

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    engineStart.cantStart = { said: "Vault key missing", at: Date.now() + 1_000 };
    await act(async () => engine.drop());

    await advance(SAY_OUT_OF_REACH_MS + 50);
    expect(screen.getByRole("status", { name: "Updating Atlas" })).toHaveTextContent(
      "Updating Atlas on this Mac…",
    );

    await tell(fake, { phase: "updated", to: "0.1.10" });
    await advance(OFFLINE_AFTER_MS + 2_000);
    expect(screen.getByRole("status", { name: "Updating Atlas" })).toHaveTextContent(
      "Updating Atlas on this Mac…",
    );
    expect(screen.queryByRole("status", { name: "Offline" })).toBeNull();
    expect(screen.queryByRole("status", { name: "Reconnecting" })).toBeNull();
    expect(screen.queryByRole("status", { name: "Atlas didn't start" })).toBeNull();

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await advance(3_000);

    expect(screen.queryByRole("status", { name: "Updating Atlas" })).toBeNull();
    expect(screen.queryByText("Atlas is back.")).toBeNull();

    signIn.verdict = "unreachable";
    engine.refusing = true;
    engineStart.cantStart = { said: "Vault key missing", at: Date.now() + 1_000 };
    await act(async () => engine.drop());
    await advance(OFFLINE_AFTER_MS + 2_000);

    expect(screen.queryByRole("status", { name: "Updating Atlas" })).toBeNull();
    expect(screen.getByRole("status", { name: "Offline" })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Atlas didn't start" })).toHaveTextContent(
      "Vault key missing",
    );

    signIn.verdict = "signed-in";
    engine.refusing = false;
    await advance(3_000);
    expect(screen.getByText("Atlas is back.")).toBeInTheDocument();
  });

  it("a failure shows a non-blocking alert banner with Try again and keeps navigation usable even when the rail is folded", async () => {
    const updates = new FakeUpdates(ARRIVED);
    const { fake, user } = await openOnThisMac({ updates });
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));

    await tell(fake, { phase: "failed", to: "0.1.10", code: 6 });
    expect(takeover()).toBeNull();
    shellNotInert();
    noRailCard();

    const banner = failureBanner();
    expect(banner).toHaveTextContent(
      "Atlas on this Mac couldn't download its update, so it stays on the version from before. Check you're online, then Try again.",
    );
    await user.click(within(banner).getByRole("button", { name: "Try again" }));
    expect(fake.updatesAgain).toBe(1);

    fireEvent.click(within(rail()).getByRole("button", { name: "Expand sidebar" }));
    await railTo(user, "Needs you");
    expect(failureBanner()).toBeVisible();
  });

  it("an engine that didn't start again says so: there is no version from before to stay on", async () => {
    const { fake } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: 8 });
    expect(takeover()).toBeNull();
    expect(failureBanner()).toHaveTextContent(
      "Atlas on this Mac didn't start again during its update, so it isn't running. Try again.",
    );
  });

  it("an app that doesn't say its build says the update can't run and how to get one that can", async () => {
    const { fake } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: null, unstamped: true });
    expect(takeover()).toBeNull();
    expect(failureBanner()).toHaveTextContent(
      "This copy of the Atlas app doesn't say which version of Atlas it was built with, so Atlas on this Mac stays on the version from before. Download the Atlas app again to update it.",
    );
  });

  it("Not now dismisses the failure banner and goes on with the Atlas from before", async () => {
    const { fake, user } = await openOnThisMac();
    await tell(fake, { phase: "failed", to: "0.1.10", code: null });
    const banner = failureBanner();
    expect(banner).toHaveTextContent(
      "Atlas on this Mac couldn't update, so it stays on the version from before. Try again.",
    );
    await user.click(within(banner).getByRole("button", { name: "Not now" }));
    expect(fake.updatesPutOff).toBe(1);
    await eventually(() => expect(queryFailureBanner()).toBeNull());
  });
});

describe("updating Atlas on Linux", () => {
  it("says this computer in the calm top bar and the failure banner", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const engine = new FakeEngine();
    const { fake } = await openOnThisMac({ platform: "linux", engine });
    await settle();

    await tell(fake, { phase: "running", to: "0.1.10", step: "service" });
    signIn.verdict = "unreachable";
    engine.refusing = true;
    await act(async () => engine.drop());
    await advance(SAY_OUT_OF_REACH_MS + 50);

    const bar = screen.getByRole("status", { name: "Updating Atlas" });
    expect(bar).toHaveTextContent("Updating Atlas on this computer…");
    expect(bar.textContent).not.toMatch(/Mac/);

    await tell(fake, { phase: "failed", to: "0.1.10", code: 6 });
    const banner = failureBanner();
    expect(banner).toHaveTextContent(
      "Atlas on this computer couldn't download its update, so it stays on the version from before. Check you're online, then Try again.",
    );
    expect(banner.textContent).not.toMatch(/Mac/);
  });
});

describe("cache and reconnect sync after an engine update", () => {
  function fakeClient(initial: SocketConnectionState = "open") {
    let state: SocketConnectionState = initial;
    const listeners = new Set<(next: SocketConnectionState) => void>();
    const reachable = vi.fn();
    const client = {
      get state() {
        return state;
      },
      onState(listener: (next: SocketConnectionState) => void) {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      reachable,
    } as unknown as EngineClient;
    const move = (next: SocketConnectionState) => {
      state = next;
      for (const listener of [...listeners]) listener(next);
    };
    return { client, move, reachable };
  }

  const methodMissing = () =>
    Promise.reject(new EngineError(RPC_ERROR_CODES.METHOD_NOT_FOUND, "not found"));

  it("clears absent methods and invalidates make-kinds on any WebSocket reconnect", async () => {
    const fake = new FakeSelfHosting();
    window.atlas = { ...window.atlas, selfHosting: fake.bridge };
    const { client, move } = fakeClient("open");
    const queries = new QueryClient();
    queries.setQueryData(["make-kinds"], null);
    queries.setQueryData(PICTURE_KEY, { accounts: [] });
    const invalidate = vi.spyOn(queries, "invalidateQueries");

    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queries}>{children}</QueryClientProvider>
    );
    renderHook(() => useEngineUpgradeSync(client, queries), { wrapper });

    const missing = vi.fn(methodMissing);
    expect(await readServed("make.kinds", missing)).toBeNull();
    expect(await readServed("make.kinds", missing)).toBeNull();
    expect(missing).toHaveBeenCalledOnce();

    act(() => {
      move("reconnecting");
      move("open");
    });

    const served = vi.fn(() => Promise.resolve([{ id: "deck", word: "Deck", available: true }]));
    expect(await readServed("make.kinds", served)).toEqual([
      { id: "deck", word: "Deck", available: true },
    ]);
    expect(served).toHaveBeenCalledOnce();
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["make-kinds"] });
    expect(queries.getQueryState(PICTURE_KEY)?.isInvalidated).toBe(false);
  });

  it("on updated, clears absent methods, wakes the socket, and invalidates queries except PICTURE_KEY", async () => {
    const fake = new FakeSelfHosting();
    window.atlas = { ...window.atlas, selfHosting: fake.bridge };
    const { client, move, reachable } = fakeClient("open");
    const queries = new QueryClient();
    queries.setQueryData(["rolodex"], [{ id: "p1" }]);
    queries.setQueryData(["make-kinds"], null);
    queries.setQueryData(PICTURE_KEY, { accounts: [] });

    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queries}>{children}</QueryClientProvider>
    );
    renderHook(() => useEngineUpgradeSync(client, queries), { wrapper });

    const missing = vi.fn(methodMissing);
    expect(await readServed("make.kinds", missing)).toBeNull();

    await tell(fake, { phase: "updated", to: "0.1.10" });

    expect(reachable).toHaveBeenCalledOnce();
    expect(queries.getQueryState(["rolodex"])?.isInvalidated).toBe(true);
    expect(queries.getQueryState(["make-kinds"])?.isInvalidated).toBe(true);
    expect(queries.getQueryState(PICTURE_KEY)?.isInvalidated).toBe(false);

    const served = vi.fn(() => Promise.resolve(["ok"]));
    expect(await readServed("make.kinds", served)).toEqual(["ok"]);

    reachable.mockClear();
    await tell(fake, { phase: "updated", to: "0.1.10" });
    expect(reachable).not.toHaveBeenCalled();

    queries.setQueryData(["rolodex"], [{ id: "p2" }]);
    act(() => move("reconnecting"));
    await tell(fake, { phase: "updated", to: "0.1.11" });
    expect(reachable).toHaveBeenCalledOnce();
    expect(queries.getQueryState(["rolodex"])?.isInvalidated).toBe(false);

    act(() => move("open"));
    expect(queries.getQueryState(["rolodex"])?.isInvalidated).toBe(true);
    expect(queries.getQueryState(PICTURE_KEY)?.isInvalidated).toBe(false);
  });

  it("in the mounted main window, updated clears absent methods and wakes a reconnecting engine", async () => {
    const engine = new FakeEngine();
    const { fake } = await openOnThisMac({ engine });
    await settle();

    const missing = vi.fn(methodMissing);
    expect(await readServed("make.kinds", missing)).toBeNull();
    expect(await readServed("make.kinds", missing)).toBeNull();
    expect(missing).toHaveBeenCalledOnce();

    await tell(fake, { phase: "updated", to: "0.1.10" });

    const served = vi.fn(() => Promise.resolve(["fresh"]));
    expect(await readServed("make.kinds", served)).toEqual(["fresh"]);
    expect(served).toHaveBeenCalledOnce();
  });

  it("holds the initial engine socket while a startup self-hosted update runs, keeps Home out of read-failed past FIRST_OPEN_MS, and connects cleanly on updated", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "checking" });
    const engine = new FakeEngine();
    let approvalCalls = 0;
    let executionCalls = 0;
    const goodApprovals = engine.handlers["approval.list"];
    const goodExecutions = engine.handlers["execution.list"];
    engine.handlers["approval.list"] = (params, call) => {
      approvalCalls += 1;
      return goodApprovals?.(params, call);
    };
    engine.handlers["execution.list"] = (params, call) => {
      executionCalls += 1;
      return goodExecutions?.(params, call);
    };

    await openOnThisMac({ fake, engine });
    const user = userOnTheClock();
    // Main's compose socket is already open to the old engine while the window holds its socket.
    composeSocket("open");
    await tell(fake, { phase: "running", to: "0.1.14", step: "service" });
    await advance(20_000);

    expect(approvalCalls).toBe(0);
    expect(executionCalls).toBe(0);
    expect(screen.queryByText(/Atlas couldn't read today's work/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();

    await tell(fake, { phase: "updated", to: "0.1.14" });
    await railTo(user, /^Needs you/);
    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
    expect(approvalCalls).toBeGreaterThan(0);
    expect(executionCalls).toBeGreaterThan(0);
  });

  it("releases the initial engine socket if the startup self-hosted update fails", async () => {
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "checking" });
    const engine = new FakeEngine();

    const { user } = await openOnThisMac({ fake, engine });
    await tell(fake, { phase: "failed", to: "0.1.14", code: 6 });

    await railTo(user, /^Needs you/);
    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
  });

  it("recovers Needs you after an older engine returned pre-lifecycle cards and then upgraded", async () => {
    const engine = new FakeEngine();
    const goodApprovals = engine.handlers["approval.list"];
    let upgraded = false;
    engine.handlers["approval.list"] = (params, call) => {
      if (!upgraded) {
        call.answer({
          cards: [
            {
              id: "legacy-card-1",
              kind: "email.send",
              account: "dana@northwind.io",
              place: "approvals",
              summary: "Legacy draft",
              heading: "Legacy draft",
              status: "pending",
              proposed_at: 1_700_000_000,
            } as unknown as ApprovalCard,
          ],
        });
        return;
      }
      goodApprovals?.(params, call);
    };

    const { fake, user } = await openOnThisMac({ engine });
    await railTo(user, /^Needs you/);
    const alert = await screen.findByRole("alert");
    await eventually(() => expect(alert).toHaveTextContent("Atlas couldn't read its cards."));

    upgraded = true;
    await tell(fake, { phase: "updated", to: "0.1.14" });
    expect(await screen.findByText("Nothing is stopping Atlas.")).toBeInTheDocument();
  });
});
