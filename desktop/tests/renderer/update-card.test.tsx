// A new Atlas is a card above the account row, not a note in the top bar.
import { act, cleanup, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ServerConnection, UpdateState } from "../../src/preload/bridge";
import type { ReleaseNotes } from "../../src/shared/release-notes";
import { updateFoot } from "../../src/renderer/app/shell/update-foot";
import { SHOW_ENGINE_UPDATING_AFTER_MS } from "../../src/renderer/app/shell/use-update";
import { readUpdateCard } from "../../src/renderer/store/update-card";
import { FakeSelfHosting } from "./fake-self-hosting";
import { FakeSettings, FakeUpdates, NO_UPDATER } from "./fake-settings";
import { openMainWindow, railTo } from "./open-main-window";

const NOTES: ReleaseNotes = {
  new: [
    { name: "What's new", sentence: "Each new version of Atlas says what changed." },
    {
      name: "Calendar holds",
      sentence: "Atlas holds time on your calendar for a deal's next step.",
    },
  ],
  fixed: ["A chat no longer turns bold again after a check-back."],
  moreFixes: 3,
};

const READY: UpdateState = {
  ...NO_UPDATER,
  latest: "0.5.0",
  available: true,
  checks: true,
  canUpdate: true,
  phase: "ready",
  progress: 100,
  latestNotes: NOTES,
};

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const card = (name: string | RegExp) => within(rail()).findByRole("region", { name });
const noCard = () => expect(rail().querySelector("[data-update-card]")).toBeNull();
const accountRow = () => within(rail()).getByRole("button", { name: /account and settings/ });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 25, 16, 0));
});
afterEach(() => {
  vi.useRealTimers();
});

describe("the update card", () => {
  it("shows the download's progress in plum, and that Atlas asks before it restarts", async () => {
    const updates = new FakeUpdates({ ...READY, phase: "downloading", progress: 42 });
    await openMainWindow({ bridge: updates.bridge });
    const getting = await card("Getting Atlas 0.5.0");
    const bar = within(getting).getByRole("progressbar", { name: "Update" });
    expect(bar).toHaveAttribute("aria-valuenow", "42");
    expect(bar.querySelector("i")).toHaveClass("bg-work");
    expect(within(getting).getByText("42%")).toBeInTheDocument();
    expect(
      within(getting).getByText("Keep working. Atlas asks before it restarts."),
    ).toBeInTheDocument();
    expect(within(getting).queryByRole("button", { name: "Restart to update" })).toBeNull();
  });

  it("a download that failed says why, and Retry checks again", async () => {
    const updates = new FakeUpdates({
      ...READY,
      phase: "failed",
      error: "Atlas couldn't check for an update. It tries again on its own.",
    });
    let checks = 0;
    const bridge = updates.bridge;
    bridge.updates.check = async () => {
      checks += 1;
    };
    const { user } = await openMainWindow({ bridge });
    const failed = await card("The update didn't finish");
    expect(
      within(failed).getByText("Atlas couldn't check for an update. It tries again on its own."),
    ).toBeInTheDocument();
    await user.click(within(failed).getByRole("button", { name: "Retry" }));
    expect(checks).toBe(1);
  });

  it("ready, clicking Update opens a blurred confirmation dialog before restarting", async () => {
    const updates = new FakeUpdates(READY);
    const { user } = await openMainWindow({ bridge: updates.bridge });
    const ready = await card("Atlas 0.5.0 is ready");
    const name = within(ready).getByText("What's new.");
    expect(name.tagName).toBe("B");
    expect(name.parentElement).toHaveTextContent(
      "What's new. Each new version of Atlas says what changed.",
    );
    expect(within(screen.getByRole("banner")).queryByText(/0\.5\.0/)).toBeNull();
    expect(within(ready).queryByRole("button", { name: "Restart to update" })).toBeNull();

    await user.click(within(ready).getByRole("button", { name: "Update" }));
    expect(updates.installs).toBe(0);

    const dialog = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    expect(
      within(dialog).getByText(/Your chats, drafts, and work stay right where they are\./),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(updates.installs).toBe(0);

    await user.click(within(ready).getByRole("button", { name: "Update" }));
    const reopened = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    await user.click(within(reopened).getByRole("button", { name: "Restart to update" }));
    expect(updates.installs).toBe(1);
    expect(within(reopened).getByRole("button", { name: "Updating…" })).toBeDisabled();
  });

  it("the update confirmation dialog hides release notes by default and expands them on click", async () => {
    const { user } = await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    await user.click(
      within(await card("Atlas 0.5.0 is ready")).getByRole("button", { name: "Update" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    expect(within(dialog).queryByRole("region", { name: "New" })).toBeNull();
    expect(within(dialog).queryByRole("region", { name: "Fixed" })).toBeNull();
    expect(within(dialog).queryByText("Plus 3 smaller fixes.")).toBeNull();

    const toggle = within(dialog).getByRole("button", { name: "Release notes" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);

    expect(toggle).toHaveAccessibleName("Hide release notes");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const added = within(dialog).getByRole("region", { name: "New" });
    expect(
      within(added)
        .getAllByRole("listitem")
        .map((line) => line.textContent),
    ).toEqual([
      "What's new. Each new version of Atlas says what changed.",
      "Calendar holds. Atlas holds time on your calendar for a deal's next step.",
    ]);
    expect(within(added).getByText("What's new.").tagName).toBe("B");
    const fixed = within(dialog).getByRole("region", { name: "Fixed" });
    expect(within(fixed).getByText(NOTES.fixed[0] ?? "")).toBeInTheDocument();
    expect(within(dialog).getByText("Plus 3 smaller fixes.")).toBeInTheDocument();

    await user.click(toggle);
    expect(within(dialog).queryByRole("region", { name: "New" })).toBeNull();
    expect(toggle).toHaveAccessibleName("Release notes");
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await user.click(within(dialog).getByRole("button", { name: "Not now" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("a part with nothing in it is left out of the notes", async () => {
    const { user } = await openMainWindow({
      bridge: new FakeUpdates({
        ...READY,
        latestNotes: { new: [], fixed: [], moreFixes: 1 },
      }).bridge,
    });
    const ready = await card("Atlas 0.5.0 is ready");
    await user.click(within(ready).getByRole("button", { name: "Update" }));
    const dialog = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    expect(within(dialog).queryByText("Plus 1 smaller fix.")).toBeNull();
    await user.click(within(dialog).getByRole("button", { name: "Release notes" }));
    expect(within(dialog).queryByRole("region", { name: "New" })).toBeNull();
    expect(within(dialog).queryByRole("region", { name: "Fixed" })).toBeNull();
    expect(within(dialog).getByText("Plus 1 smaller fix.")).toBeInTheDocument();
  });

  it("a feed without notes still offers the update, with no highlight and no Release notes link", async () => {
    const updates = new FakeUpdates({ ...READY, latestNotes: null });
    const { user } = await openMainWindow({ bridge: updates.bridge });
    const ready = await card("Atlas 0.5.0 is ready");
    expect(within(ready).queryByRole("button", { name: "See what's new" })).toBeNull();
    expect(within(ready).queryByText(/Atlas says/)).toBeNull();
    await user.click(within(ready).getByRole("button", { name: "Update" }));
    const dialog = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    expect(within(dialog).queryByRole("button", { name: "Release notes" })).toBeNull();
    expect(within(dialog).queryByRole("region", { name: "New" })).toBeNull();
    expect(within(dialog).queryByRole("region", { name: "Fixed" })).toBeNull();
    expect(within(dialog).getByRole("button", { name: "Restart to update" })).toBeEnabled();
  });

  it("when moveRequired is true, shows Move to Applications and calls moveToApplications", async () => {
    const updates = new FakeUpdates({ ...READY, moveRequired: true });
    const { user } = await openMainWindow({ bridge: updates.bridge });
    const moveCard = await card("Atlas 0.5.0 is available");
    expect(within(moveCard).getByText("Move Atlas to Applications to update")).toBeInTheDocument();
    await user.click(within(moveCard).getByRole("button", { name: "Move to Applications" }));
    expect(updates.moves).toBe(1);
  });

  it("when waiting for active work, shows waiting copy and Stop and update on the card and open dialog", async () => {
    const updates = new FakeUpdates(READY);
    const { user } = await openMainWindow({ bridge: updates.bridge });
    await user.click(
      within(await card("Atlas 0.5.0 is ready")).getByRole("button", { name: "Update" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Update to Atlas 0.5.0" });
    await act(async () => {
      updates.push({ ...READY, phase: "waiting" });
    });
    expect(within(dialog).getByText("Restarting once current work finishes…")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Stop and update" }));
    expect(updates.stopAndInstalls).toBe(1);

    cleanup();
    const waitingUpdates = new FakeUpdates({ ...READY, phase: "waiting" });
    const second = await openMainWindow({ bridge: waitingUpdates.bridge });
    const waitingCard = await card("Updating to Atlas 0.5.0");
    expect(within(waitingCard).getByText("Waiting for active work to finish…")).toBeInTheDocument();
    await second.user.click(within(waitingCard).getByRole("button", { name: "Stop and update" }));
    expect(waitingUpdates.stopAndInstalls).toBe(1);
  });
});

describe("Later", () => {
  it("puts the card away for the day, across a restart; the menu keeps Restart to update", async () => {
    const updates = new FakeUpdates(READY);
    const first = await openMainWindow({ bridge: updates.bridge });
    await first.user.click(
      within(await card("Atlas 0.5.0 is ready")).getByRole("button", { name: "Later" }),
    );
    noCard();
    expect(accountRow().querySelector("[data-rail-lost-dot]")).not.toBeNull();
    expect(accountRow()).toHaveAccessibleName(/an update is ready/);
    await first.user.click(accountRow());
    const menu = await screen.findByRole("menu", { name: "Account and settings" });
    await first.user.click(within(menu).getByRole("menuitem", { name: "Restart to update" }));
    expect(updates.installs).toBe(1);

    cleanup();
    vi.setSystemTime(new Date(2026, 10, 25, 23, 59));
    await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();
    expect(accountRow().querySelector("[data-rail-lost-dot]")).not.toBeNull();
  });

  it("the next day the card is back, if the update still waits", async () => {
    const first = await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    await first.user.click(
      within(await card("Atlas 0.5.0 is ready")).getByRole("button", { name: "Later" }),
    );
    noCard();

    cleanup();
    vi.setSystemTime(new Date(2026, 10, 26, 0, 1));
    await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    expect(await card("Atlas 0.5.0 is ready")).toBeInTheDocument();
    expect(accountRow().querySelector("[data-rail-lost-dot]")).toBeNull();
    expect(accountRow()).not.toHaveAccessibleName(/an update is ready/);
  });

  it("put off for one version, a newer one's card still shows", async () => {
    const updates = new FakeUpdates(READY);
    const { user } = await openMainWindow({ bridge: updates.bridge });
    await user.click(
      within(await card("Atlas 0.5.0 is ready")).getByRole("button", { name: "Later" }),
    );
    updates.push({ ...READY, latest: "0.6.0" });
    expect(await card("Atlas 0.6.0 is ready")).toBeInTheDocument();
  });

  it("a folded rail has no room for the card: the update waits in the menu", async () => {
    const { user } = await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    await card("Atlas 0.5.0 is ready");
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    noCard();
    expect(accountRow().querySelector("[data-rail-lost-dot]")).not.toBeNull();
    await user.click(accountRow());
    const menu = await screen.findByRole("menu", { name: "Account and settings" });
    expect(within(menu).getByRole("menuitem", { name: "Restart to update" })).toBeInTheDocument();
  });

  it("the menu has no Restart to update while the card shows it", async () => {
    const { user } = await openMainWindow({ bridge: new FakeUpdates(READY).bridge });
    await card("Atlas 0.5.0 is ready");
    await user.click(accountRow());
    const menu = await screen.findByRole("menu", { name: "Account and settings" });
    expect(within(menu).queryByRole("menuitem", { name: "Restart to update" })).toBeNull();
  });
});

describe("after the restart", () => {
  const ARRIVED: UpdateState = {
    ...NO_UPDATER,
    checks: true,
    canUpdate: true,
    latest: "0.4.2",
    justUpdated: true,
    currentNotes: NOTES,
  };

  it("the first launch says what the version brought, once", async () => {
    const { user } = await openMainWindow({ bridge: new FakeUpdates(ARRIVED).bridge });
    const arrived = await card("You're on Atlas 0.4.2");
    await user.click(within(arrived).getByRole("button", { name: "See what's new" }));
    expect(
      await screen.findByRole("dialog", { name: "What's new in Atlas 0.4.2" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await user.click(within(arrived).getByRole("button", { name: "Close" }));
    noCard();

    cleanup();
    await openMainWindow({ bridge: new FakeUpdates(ARRIVED).bridge });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();
  });

  it("with the rail folded, the card waits until the rail is open", async () => {
    const first = await openMainWindow({
      bridge: new FakeUpdates({ ...ARRIVED, justUpdated: false }).bridge,
    });
    await first.user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    cleanup();
    await openMainWindow({ bridge: new FakeUpdates(ARRIVED).bridge });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();
    cleanup();
    const third = await openMainWindow({ bridge: new FakeUpdates(ARRIVED).bridge });
    await third.user.click(within(rail()).getByRole("button", { name: "Expand sidebar" }));
    expect(await card("You're on Atlas 0.4.2")).toBeInTheDocument();
  });

  it("while a newer update's card takes the spot, the first launch's card waits", async () => {
    await openMainWindow({
      bridge: new FakeUpdates({
        ...ARRIVED,
        latest: "0.5.0",
        available: true,
        phase: "downloading",
        progress: 10,
      }).bridge,
    });
    await card("Getting Atlas 0.5.0");
    expect(within(rail()).queryByRole("region", { name: /You're on/ })).toBeNull();
    cleanup();
    await openMainWindow({ bridge: new FakeUpdates(ARRIVED).bridge });
    expect(await card("You're on Atlas 0.4.2")).toBeInTheDocument();
  });

  it("a launch the updater didn't bring, or of a version without notes, says nothing", async () => {
    await openMainWindow({
      bridge: new FakeUpdates({ ...ARRIVED, justUpdated: false }).bridge,
    });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();
    cleanup();
    await openMainWindow({ bridge: new FakeUpdates({ ...ARRIVED, currentNotes: null }).bridge });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();
  });
});

describe("Settings › Updates", () => {
  it("shows what is new in the version running, under its row", async () => {
    const updates = new FakeUpdates({ ...NO_UPDATER, currentNotes: NOTES });
    const { user } = await openMainWindow({
      bridge: updates.bridge,
      sources: new FakeSettings().sources,
    });
    await railTo(user, "Settings");
    await user.click(await screen.findByRole("button", { name: "Updates" }));
    const notes = await screen.findByRole("region", { name: "What's new in Atlas 0.4.2" });
    expect(within(notes).getByText("Each new version of Atlas says what changed.")).toBeVisible();
    expect(within(notes).getByText("Plus 3 smaller fixes.")).toBeInTheDocument();
  });
});

describe("a screen with no rail", () => {
  const restart = /^Update Atlas to 0\.5\.0/;

  it("Welcome still says a newer Atlas is ready, with Restart to update", async () => {
    const updates = new FakeUpdates(READY);
    const { user } = await openMainWindow({ server: null, bridge: updates.bridge });
    expect(await screen.findByRole("heading", { name: "Welcome to Atlas" })).toBeVisible();
    expect(screen.getByText("Atlas 0.5.0 is available")).toBeVisible();
    const key = screen.getByRole("button", { name: restart });
    expect(key).toHaveTextContent("Restart to update");
    await user.click(key);
    expect(updates.installs).toBe(1);
    expect(screen.getByRole("button", { name: restart })).toHaveTextContent("Updating…");
  });

  it("a build that can't install itself still shows the note, and the press says why", async () => {
    const updates = new FakeUpdates({
      ...NO_UPDATER,
      latest: "0.5.0",
      available: true,
      checks: true,
    });
    updates.refusal = "This build cannot start an update from here. Reinstall Atlas to update it.";
    const { user } = await openMainWindow({ server: null, bridge: updates.bridge });
    await user.click(await screen.findByRole("button", { name: restart }));
    expect(
      await screen.findByText(
        "This build cannot start an update from here. Reinstall Atlas to update it.",
      ),
    ).toBeInTheDocument();
  });

  it("Welcome shows Move to Applications when moveRequired and Stop and update while waiting", async () => {
    const moveUpdates = new FakeUpdates({ ...READY, moveRequired: true });
    const first = await openMainWindow({ server: null, bridge: moveUpdates.bridge });
    expect(await screen.findByText("Move Atlas to Applications to update")).toBeVisible();
    await first.user.click(screen.getByRole("button", { name: "Move to Applications" }));
    expect(moveUpdates.moves).toBe(1);

    cleanup();
    const waitingUpdates = new FakeUpdates({ ...READY, phase: "waiting" });
    const second = await openMainWindow({ server: null, bridge: waitingUpdates.bridge });
    expect(await screen.findByText("Waiting for active work to finish…")).toBeVisible();
    await second.user.click(screen.getByRole("button", { name: "Stop and update" }));
    expect(waitingUpdates.stopAndInstalls).toBe(1);
  });
});

describe("updateFoot with a self-hosted engine update", () => {
  const TOLD = { later: null, arrived: null, arrivalClosed: false };
  const ARRIVED: UpdateState = {
    ...NO_UPDATER,
    checks: true,
    canUpdate: true,
    current: "0.4.2",
    latest: "0.4.2",
    justUpdated: true,
    currentNotes: NOTES,
  };

  it("keeps an active desktop update above any engine update", () => {
    expect(
      updateFoot({
        state: { ...READY, phase: "downloading", progress: 30 },
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "running", to: "0.4.2", step: "service" },
      }),
    ).toEqual({ card: { kind: "getting", version: "0.5.0", progress: 30 }, waiting: false });
  });

  it("suppresses arrived while checking and keeps an active desktop update above checking", () => {
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "checking" },
      }),
    ).toEqual({ card: null, waiting: false });
    expect(
      updateFoot({
        state: { ...READY, phase: "downloading", progress: 30 },
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "checking" },
      }),
    ).toEqual({ card: { kind: "getting", version: "0.5.0", progress: 30 }, waiting: false });
  });

  it("shows engine-waiting and holds back arrived while waiting", () => {
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "waiting", to: "0.4.2" },
      }),
    ).toEqual({ card: { kind: "engine-waiting", version: "0.4.2" }, waiting: false });
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: true,
        engine: { phase: "waiting", to: "0.4.2" },
      }),
    ).toEqual({ card: null, waiting: false });
  });

  it("hides both engine-updating and arrived during the grace window, then shows engine-updating", () => {
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "running", to: "0.4.2", step: "packages" },
        showEngineUpdating: false,
      }),
    ).toEqual({ card: null, waiting: false });
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "running", to: "0.4.2", step: "service" },
        showEngineUpdating: true,
      }),
    ).toEqual({
      card: { kind: "engine-updating", version: "0.4.2", step: "service" },
      waiting: false,
    });
  });

  it("suppresses arrived while failed and shows arrived once updated", () => {
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "failed", to: "0.4.2", code: 6 },
      }),
    ).toEqual({ card: null, waiting: false });
    expect(
      updateFoot({
        state: ARRIVED,
        told: TOLD,
        today: "2026-11-25",
        folded: false,
        engine: { phase: "updated", to: "0.4.2" },
      }),
    ).toEqual({
      card: { kind: "arrived", version: "0.4.2", notes: NOTES },
      waiting: false,
    });
  });
});

describe("engine update cards in the rail", () => {
  const SELF_HOSTED: ServerConnection = {
    serverUrl: "http://127.0.0.1:8700",
    token: "engine-token",
    selfHosted: true,
  };
  const ARRIVED: UpdateState = {
    ...NO_UPDATER,
    checks: true,
    canUpdate: true,
    current: "0.4.2",
    latest: "0.4.2",
    justUpdated: true,
    currentNotes: NOTES,
  };

  it("checking suppresses arrived without writing localStorage until checking settles to none", async () => {
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "checking" });
    await openMainWindow({
      server: SELF_HOSTED,
      bridge: { ...new FakeUpdates(ARRIVED).bridge, selfHosting: fake.bridge },
    });
    await within(rail()).findByRole("button", { name: /account and settings/ });

    noCard();
    expect(readUpdateCard().arrived).toBeNull();

    await act(async () => {
      fake.updates({ phase: "none" });
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
    expect(await card("You're on Atlas 0.4.2")).toBeInTheDocument();
    expect(readUpdateCard().arrived).toBe("0.4.2");
  });

  it("fast (<2s) running -> updated shows no card flash and transitions straight to arrived", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 25, 16, 0));
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "running", to: "0.4.2", step: "service" });
    await openMainWindow({
      server: SELF_HOSTED,
      bridge: { ...new FakeUpdates(ARRIVED).bridge, selfHosting: fake.bridge },
    });
    await within(rail()).findByRole("button", { name: /account and settings/ });

    await act(() => vi.advanceTimersByTimeAsync(SHOW_ENGINE_UPDATING_AFTER_MS - 500));
    noCard();

    await act(async () => {
      fake.updates({ phase: "updated", to: "0.4.2" });
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(await card("You're on Atlas 0.4.2")).toBeInTheDocument();
  });

  it("slow (>2s) running shows Finishing Atlas card with step subline and holds back arrived until updated", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 25, 16, 0));
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "running", to: "0.4.2", step: "packages" });
    await openMainWindow({
      server: SELF_HOSTED,
      bridge: { ...new FakeUpdates(ARRIVED).bridge, selfHosting: fake.bridge },
    });
    await within(rail()).findByRole("button", { name: /account and settings/ });
    noCard();

    await act(() => vi.advanceTimersByTimeAsync(SHOW_ENGINE_UPDATING_AFTER_MS + 50));
    const updatingCard = await card("Finishing Atlas 0.4.2");
    expect(within(updatingCard).getByRole("progressbar", { name: "Update" })).toBeInTheDocument();
    expect(within(updatingCard).getByText("Preparing update…")).toBeInTheDocument();
    expect(within(rail()).queryByRole("region", { name: /You're on/ })).toBeNull();

    await act(async () => {
      fake.updates({ phase: "running", to: "0.4.2", step: "service" });
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(within(updatingCard).getByText("Restarting engine…")).toBeInTheDocument();

    await act(async () => {
      fake.updates({ phase: "updated", to: "0.4.2" });
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(await card("You're on Atlas 0.4.2")).toBeInTheDocument();
  });

  it("waiting shows Finishing Atlas card with waiting subline and hides when folded", async () => {
    const fake = new FakeSelfHosting();
    fake.updates({ phase: "waiting", to: "0.4.2" });
    const { user } = await openMainWindow({
      server: SELF_HOSTED,
      bridge: { ...new FakeUpdates(ARRIVED).bridge, selfHosting: fake.bridge },
    });
    const waitingCard = await card("Finishing Atlas 0.4.2");
    expect(
      within(waitingCard).getByText("Waiting until your current work finishes."),
    ).toBeInTheDocument();
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    noCard();
  });
});
