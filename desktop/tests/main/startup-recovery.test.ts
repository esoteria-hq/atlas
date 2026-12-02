// When Atlas can't start (its window's page fails to load, never mounts, or dies again and again
// before the launch counts as started, or main throws while starting), a small window of its own
// says so instead of nothing, and offers what can get the user going: an update, the last version
// that started on this computer, and the error to copy into a bug report.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UpdateState } from "../../src/preload/bridge";
import type { Build, Startups } from "../../src/main/startups";
import {
  ACTION_SCHEME,
  MOUNT_LIMIT_MS,
  STEADY_MS,
  startupGuard,
  type UpdatesPort,
} from "../../src/main/startup-recovery";

const COMMIT = "0123456789ab".padEnd(40, "c");
const ABOUT = "Electron 39.0.0, Chrome 142.0, macOS 15.5 (darwin arm64)";
const build = (version: string): Build => ({ version, commit: COMMIT });
const NOT_FOUND = {
  code: -6,
  description: "ERR_FILE_NOT_FOUND",
  url: "file:///Atlas/index.html",
  mainFrame: true,
};

function starting({
  lastStarted = null,
  commit = COMMIT,
}: { lastStarted?: Build | null; commit?: string | null } = {}) {
  const shown: string[] = [];
  const copied: string[] = [];
  const opened: string[] = [];
  const kept: Startups = { lastStarted, couldNotStart: null };
  const counts = { hidden: 0, quits: 0 };
  const guard = startupGuard({
    version: "0.1.4",
    build: commit,
    about: ABOUT,
    startups: {
      read: () => ({ ...kept }),
      started: (each) => {
        kept.lastStarted = each;
      },
      couldNotStart: (each) => {
        kept.couldNotStart = each;
      },
    },
    download: (each) => `https://downloads.example.com/Atlas-${each.version}.dmg`,
    show: (html) => shown.push(html),
    hideMain: () => {
      counts.hidden += 1;
    },
    copy: (text) => copied.push(text),
    open: (url) => opened.push(url),
    quit: () => {
      counts.quits += 1;
    },
    log: () => undefined,
  });
  guard.opened();
  return { guard, shown, copied, opened, kept, counts, page: () => shown.at(-1) ?? "" };
}

function updates(state: Partial<UpdateState>) {
  let value: UpdateState = {
    current: "0.1.4",
    latest: null,
    available: false,
    tooOld: false,
    checks: true,
    canUpdate: true,
    phase: "idle",
    ...state,
  };
  const listeners = new Set<() => void>();
  const installs: number[] = [];
  let refusal: string | null = null;
  const port: UpdatesPort = {
    state: () => value,
    onState: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    installAtFailedStart: () => {
      installs.push(1);
      return Promise.resolve(refusal);
    },
  };
  return {
    port,
    installs,
    refuse: (words: string) => {
      refusal = words;
    },
    become: (next: Partial<UpdateState>) => {
      value = { ...value, ...next };
      for (const listener of listeners) listener();
    },
  };
}

const action = (name: string) => `${ACTION_SCHEME}:${name}`;

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("a start", () => {
  it("that mounts its window and stays up keeps this version as started, and shows nothing", () => {
    const run = starting();
    run.guard.mounted();
    vi.advanceTimersByTime(STEADY_MS - 1);
    expect(run.kept.lastStarted).toBeNull();
    vi.advanceTimersByTime(1);
    expect(run.kept.lastStarted).toEqual(build("0.1.4"));
    vi.advanceTimersByTime(MOUNT_LIMIT_MS);
    expect(run.shown).toEqual([]);
  });

  it("of a build with no identity (development) keeps nothing", () => {
    const run = starting({ commit: null });
    run.guard.mounted();
    vi.advanceTimersByTime(STEADY_MS);
    expect(run.kept).toEqual({ lastStarted: null, couldNotStart: null });
  });

  it("that is quitting (a sign-out reopening Atlas, Quit) shows nothing, whatever follows", () => {
    const run = starting();
    run.guard.stop();
    run.guard.loadFailed(NOT_FOUND);
    run.guard.gone({ reason: "killed", exitCode: 9 });
    run.guard.gone({ reason: "killed", exitCode: 9 });
    vi.advanceTimersByTime(MOUNT_LIMIT_MS);
    expect(run.shown).toEqual([]);
    expect(run.kept).toEqual({ lastStarted: null, couldNotStart: null });
  });
});

describe("the could-not-start window", () => {
  it("shows when the window's page fails to load, in place of the main window", () => {
    const run = starting();
    run.guard.loadFailed(NOT_FOUND);
    expect(run.shown).toHaveLength(1);
    expect(run.page()).toContain("Atlas couldn&#39;t start");
    expect(run.page()).toContain("ERR_FILE_NOT_FOUND");
    expect(run.counts.hidden).toBe(1);
    expect(run.guard.failed()).toBe(true);
    expect(run.kept.couldNotStart).toEqual(build("0.1.4"));
    run.guard.mounted();
    vi.advanceTimersByTime(STEADY_MS);
    expect(run.kept.lastStarted).toBeNull();
  });

  it("doesn't show for a load another replaced, or a frame inside the page", () => {
    const run = starting();
    run.guard.loadFailed({ ...NOT_FOUND, code: -3, description: "ERR_ABORTED" });
    run.guard.loadFailed({ ...NOT_FOUND, mainFrame: false });
    expect(run.shown).toEqual([]);
  });

  // A bundle whose script fails before React mounts still paints a blank first frame.
  it("shows when the window never mounts, and doesn't keep its version as started", () => {
    const run = starting();
    vi.advanceTimersByTime(MOUNT_LIMIT_MS - 1);
    expect(run.shown).toEqual([]);
    vi.advanceTimersByTime(1);
    expect(run.page()).toContain("Atlas&#39;s window didn&#39;t open.");
    expect(run.kept).toEqual({ lastStarted: null, couldNotStart: build("0.1.4") });
  });

  it("shows when the page dies twice before the launch has started", () => {
    const run = starting();
    run.guard.gone({ reason: "crashed", exitCode: 11 });
    expect(run.shown).toEqual([]);
    run.guard.mounted();
    run.guard.gone({ reason: "oom", exitCode: 5 });
    expect(run.shown).toHaveLength(1);
    expect(run.page()).toContain("crashed");
    vi.advanceTimersByTime(STEADY_MS);
    expect(run.kept.lastStarted).toBeNull();
  });

  it("doesn't show for deaths once the launch has started, nor for a clean exit", () => {
    const run = starting();
    run.guard.gone({ reason: "clean-exit", exitCode: 0 });
    run.guard.mounted();
    vi.advanceTimersByTime(STEADY_MS);
    run.guard.gone({ reason: "crashed", exitCode: 11 });
    run.guard.gone({ reason: "crashed", exitCode: 11 });
    run.guard.loadFailed(NOT_FOUND);
    expect(run.shown).toEqual([]);
    expect(run.guard.failed()).toBe(false);
  });

  it("shows when main throws while starting, with the error", () => {
    const run = starting();
    run.guard.threw(new Error("tray <icon> missing"));
    expect(run.page()).toContain("tray &lt;icon&gt; missing");
  });

  it("offers Update when a newer version is ready, installing it whatever the keys say", async () => {
    const run = starting({ lastStarted: build("0.1.3") });
    const update = updates({ latest: "0.1.5", available: true, phase: "ready" });
    run.guard.useUpdates(update.port);
    run.guard.loadFailed(NOT_FOUND);
    expect(run.page()).toContain("Update to 0.1.5");
    expect(run.page()).toContain(`href="${action("update")}"`);
    expect(run.page()).not.toContain("Download Atlas 0.1.3");
    await run.guard.act(action("update"));
    expect(update.installs).toHaveLength(1);
  });

  it("follows the updater while it shows: checking, downloading, then Update", () => {
    const run = starting();
    const update = updates({ phase: "checking" });
    run.guard.useUpdates(update.port);
    run.guard.threw(new Error("boom"));
    expect(run.page()).toContain("Checking for a newer version");
    update.become({ phase: "downloading", latest: "0.1.5", available: true, progress: 40 });
    expect(run.page()).toContain("Downloading Atlas 0.1.5 (40%)");
    update.become({ phase: "ready", progress: 100 });
    expect(run.page()).toContain("Update to 0.1.5");
  });

  it("says why when the updater refuses to install", async () => {
    const run = starting();
    const update = updates({ latest: "0.1.5", available: true, phase: "ready" });
    update.refuse("The update is not ready. Wait for the download, or check again.");
    run.guard.useUpdates(update.port);
    run.guard.threw(new Error("boom"));
    await run.guard.act(action("update"));
    expect(run.page()).toContain("The update is not ready.");
  });

  it("offers the last version that started here when there is no newer one", async () => {
    const run = starting({ lastStarted: build("0.1.3") });
    run.guard.useUpdates(updates({ latest: "0.1.4", phase: "idle" }).port);
    run.guard.loadFailed(NOT_FOUND);
    expect(run.page()).toContain("Atlas 0.1.3 started on this computer before");
    expect(run.page()).toContain("Download Atlas 0.1.3");
    expect(run.page()).not.toContain("Update to");
    await run.guard.act(action("download"));
    expect(run.opened).toEqual(["https://downloads.example.com/Atlas-0.1.3.dmg"]);
  });

  it("offers no download when the last version that started is this one", () => {
    const run = starting({ lastStarted: build("0.1.4") });
    run.guard.threw(new Error("boom"));
    expect(run.page()).not.toContain("Download Atlas");
    expect(run.page()).toContain("Quit Atlas and open it again");
  });

  it("copies the error and the versions for a bug report", async () => {
    const run = starting({ lastStarted: build("0.1.3") });
    run.guard.loadFailed(NOT_FOUND);
    await run.guard.act(action("copy"));
    const [text = ""] = run.copied;
    expect(text).toContain("Atlas 0.1.4 (0123456789ab) couldn't start");
    expect(text).toContain("ERR_FILE_NOT_FOUND (-6) file:///Atlas/index.html");
    expect(text).toContain(ABOUT);
    expect(text).toContain("Last version that started on this computer: 0.1.3 (0123456789ab)");
    expect(run.page()).toContain("Copied");
  });

  it("quits Atlas, and takes no other address as an action", async () => {
    const run = starting();
    run.guard.threw(new Error("boom"));
    expect(await run.guard.act("https://example.com/")).toBe(false);
    expect(await run.guard.act(action("quit"))).toBe(true);
    expect(run.counts.quits).toBe(1);
  });

  it("shows once however many ways the start fails, and again when asked for", () => {
    const run = starting();
    run.guard.threw(new Error("boom"));
    run.guard.loadFailed(NOT_FOUND);
    run.guard.gone({ reason: "crashed", exitCode: 11 });
    run.guard.gone({ reason: "crashed", exitCode: 11 });
    vi.advanceTimersByTime(MOUNT_LIMIT_MS);
    expect(run.shown).toHaveLength(1);
    expect(run.page()).toContain("boom");
    run.guard.showAgain();
    expect(run.shown).toHaveLength(2);
  });

  it("follows the system's light or dark look, sealed: no script, nothing loaded", () => {
    const run = starting();
    run.guard.threw(new Error("boom"));
    expect(run.page()).toContain("@media (prefers-color-scheme:dark)");
    expect(run.page()).toContain("default-src 'none'; style-src 'unsafe-inline'");
    expect(run.page()).not.toMatch(/<script|src=|url\(/);
  });
});
