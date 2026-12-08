// Desktop update behavior through the same state/install interface the bridge exposes.
import { describe, expect, it } from "vitest";
import {
  CANT_GET_UPDATE,
  createUpdater,
  withoutUpdater,
  type UpdateDriver,
  type UpdateReceipt,
} from "../../src/main/updater";
import { coordinateQuit } from "../../src/main/update-quit";
import { readyToInstall } from "../../src/shared/update-phase";

const COMMIT = "a".repeat(40);
const DAY = 24 * 3600_000;
const NOW = Date.UTC(2026, 10, 2);

function setup({
  builtAt = NOW,
  latest = "0.5.0",
  couldNotStart = null,
}: { builtAt?: number | null; latest?: string; couldNotStart?: string | null } = {}) {
  const installs: boolean[] = [];
  let receipt: UpdateReceipt | null = null;
  let failDownload = false;
  let busy = false;
  let failPrepare = false;
  let failCheck = false;
  let saveFailure = false;
  const driver: UpdateDriver = {
    check: async () => {
      if (failCheck) throw new Error("The release feed is offline.");
      return { version: latest, commit: COMMIT, available: latest !== "0.4.2" };
    },
    download: async (_target, progress) => {
      progress(50);
      if (failDownload) throw new Error("The download was interrupted.");
    },
    prepare: async () => {
      if (failPrepare) throw new Error("The signature was refused.");
    },
    install: (relaunch) => {
      installs.push(relaunch);
    },
  };
  const updater = createUpdater({
    current: "0.4.2",
    build: "b".repeat(40),
    builtAt,
    now: () => NOW,
    driver,
    compatibility: async () => ({ min_version: "0.0.0", version: "0.1.0", build: null }),
    busy: () => busy,
    couldNotStart,
    prepare: async () => {
      if (saveFailure) throw new Error("Drafts could not be saved.");
    },
    receipt: {
      read: () => receipt,
      write: (value) => {
        receipt = value;
      },
    },
    publish: () => undefined,
  });
  return {
    updater,
    installs,
    failDownload: () => {
      failDownload = true;
    },
    busy: () => {
      busy = true;
    },
    failPrepare: () => {
      failPrepare = true;
    },
    failCheck: () => {
      failCheck = true;
    },
    saveFailure: () => {
      saveFailure = true;
    },
  };
}

describe("desktop updates", () => {
  it("a build 14 days old must update once a newer build is out", async () => {
    const { updater } = setup({ builtAt: NOW - 14 * DAY });
    await updater.check();
    expect(updater.state()).toMatchObject({ tooOld: true, tooOldBecause: "age", latest: "0.5.0" });
  });

  it("a newer build, a build with nothing newer out, or one of unknown age keeps going", async () => {
    for (const [builtAt, latest] of [
      [NOW - 13 * DAY, "0.5.0"],
      [NOW - 90 * DAY, "0.4.2"],
      [null, "0.5.0"],
    ] as const) {
      const { updater } = setup({ builtAt, latest });
      await updater.check();
      expect(updater.state()).toMatchObject({ tooOld: false, tooOldBecause: null });
    }
  });

  it("downloads without restarting, then installs only when the rep chooses", async () => {
    const { updater, installs } = setup();
    await updater.check();
    expect(updater.state()).toMatchObject({ latest: "0.5.0", phase: "ready", available: true });
    expect(installs).toEqual([]);
    expect(await updater.install()).toBeNull();
    expect(installs).toEqual([true]);
  });
  it("keeps a verified download installable when a later check is offline", async () => {
    const { updater, failCheck, installs } = setup();
    await updater.check();
    failCheck();
    await updater.check();
    expect(updater.state()).toMatchObject({ phase: "ready", error: null, progress: 100 });
    expect(await updater.install()).toBeNull();
    expect(installs).toEqual([true]);
  });
  it("does not download again or publish a failed state while the same build is already ready", async () => {
    let downloads = 0;
    let offline = false;
    const phases: string[] = [];
    const updater = createUpdater({
      current: "0.4.2",
      build: "b".repeat(40),
      builtAt: NOW,
      now: () => NOW,
      driver: {
        check: async () => {
          if (offline) throw new Error("The release feed is offline.");
          return { version: "0.5.0", commit: COMMIT, available: true };
        },
        download: async (_target, progress) => {
          downloads += 1;
          progress(100);
        },
        prepare: async () => undefined,
        install: () => undefined,
      },
      compatibility: async () => ({ min_version: "0.0.0" }),
      busy: () => false,
      prepare: async () => undefined,
      receipt: { read: () => null, write: () => undefined },
      publish: (state) => {
        phases.push(state.phase);
      },
    });
    await updater.check();
    expect(downloads).toBe(1);
    phases.length = 0;

    await updater.check();
    expect(downloads).toBe(1);
    expect(phases).not.toContain("downloading");
    expect(phases).not.toContain("failed");

    offline = true;
    await updater.check();
    expect(updater.state()).toMatchObject({ phase: "ready", error: null, progress: 100 });
    expect(phases).not.toContain("failed");
  });
  it("a check or download the updater fails says so in plain words, never the updater's own", async () => {
    for (const fail of ["failCheck", "failDownload"] as const) {
      const run = setup();
      run[fail]();
      await run.updater.check();
      expect(run.updater.state()).toMatchObject({ phase: "failed", error: CANT_GET_UPDATE });
    }
  });
  it("keeps a verified download installable when a later check's download fails", async () => {
    const { updater, failDownload, installs } = setup();
    await updater.check();
    failDownload();
    await updater.check();
    expect(updater.state()).toMatchObject({ phase: "ready", latest: "0.5.0" });
    expect(await updater.install()).toBeNull();
    expect(installs).toEqual([true]);
  });
  it.each(["failDownload", "failPrepare", "saveFailure"] as const)(
    "%s leaves Atlas running with a retryable failure",
    async (failure) => {
      const setupResult = setup();
      if (failure === "failDownload") setupResult[failure]();
      await setupResult.updater.check();
      if (failure !== "failDownload") setupResult[failure]();
      expect(await setupResult.updater.install()).not.toBeNull();
      expect(setupResult.installs).toEqual([]);
    },
  );
  it("does not restart during Dictate or Compose", async () => {
    const { updater, busy, installs } = setup();
    await updater.check();
    busy();
    expect(await updater.install()).toContain("Dictate and Compose");
    expect(installs).toEqual([]);
  });
  it("ordinary quit installs without reopening the app", async () => {
    const { updater, installs } = setup();
    await updater.check();
    expect(await updater.install(false)).toBeNull();
    expect(installs).toEqual([false]);
  });
  it("refuses a second install once handoff began", async () => {
    const { updater, installs } = setup();
    await updater.check();
    await updater.install();
    expect(await updater.install()).toContain("already installing");
    expect(installs).toEqual([true]);
  });
});

describe("a version that couldn't start on this computer", () => {
  it("isn't installed on its own again, but the user may still choose it", async () => {
    const { updater, installs } = setup({ couldNotStart: "0.5.0" });
    await updater.check();
    expect(updater.state()).toMatchObject({ phase: "ready", latest: "0.5.0" });
    expect(updater.heldBack()).toBe(true);
    expect(await updater.installOnItsOwn(false)).toContain("couldn't start");
    expect(installs).toEqual([]);
    expect(await updater.install()).toBeNull();
    expect(installs).toEqual([true]);
  });

  it("holds back only that version: a newer one installs on its own as before", async () => {
    const { updater, installs } = setup({ couldNotStart: "0.4.9" });
    await updater.check();
    expect(updater.heldBack()).toBe(false);
    expect(await updater.installOnItsOwn(false)).toBeNull();
    expect(installs).toEqual([false]);
  });
});

describe("the could-not-start window's Update", () => {
  it("installs though the keys still look busy: nothing records while Atlas can't start", async () => {
    const { updater, busy, installs } = setup();
    await updater.check();
    busy();
    expect(await updater.install()).toContain("Dictate and Compose");
    expect(await updater.installAtFailedStart()).toBeNull();
    expect(installs).toEqual([true]);
  });
});

describe("a development build", () => {
  it("knows only its own version", () => {
    expect(withoutUpdater("0.4.2")).toMatchObject({
      current: "0.4.2",
      latest: null,
      checks: false,
      canUpdate: false,
    });
  });
});

describe("relaunch verification", () => {
  it("keeps an unsuccessful upgrade visible after startup checks", async () => {
    const updater = createUpdater({
      current: "0.4.2",
      build: "b".repeat(40),
      builtAt: null,
      compatibility: async () => null,
      busy: () => false,
      prepare: async () => undefined,
      driver: {
        check: async () => ({ version: "0.4.2", commit: "b".repeat(40), available: false }),
        download: async () => undefined,
        prepare: async () => undefined,
        install: () => undefined,
      },
      receipt: { read: () => ({ version: "0.5.0", commit: COMMIT }), write: () => undefined },
      publish: () => undefined,
    });
    await updater.check();
    expect(updater.state().error).toContain("did not finish");
  });
});

it("saves drafts before staging the native installer and rechecks shutdown after saving", async () => {
  const events: string[] = [];
  let shutdown = false;
  const updater = createUpdater({
    current: "0.4.2",
    build: null,
    builtAt: null,
    compatibility: async () => null,
    busy: () => shutdown,
    prepare: async () => {
      events.push("drafts");
      shutdown = true;
    },
    receipt: { read: () => null, write: () => undefined },
    publish: () => undefined,
    driver: {
      check: async () => ({ version: "0.5.0", commit: COMMIT, available: true }),
      download: async () => undefined,
      prepare: async () => {
        events.push("native");
      },
      install: () => {
        events.push("install");
      },
    },
  });
  await updater.check();
  expect(await updater.install()).not.toBeNull();
  expect(events).toEqual(["drafts"]);
});

const aTurn = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("a later check while an update is ready", () => {
  function heldSecondCheck(second = "0.5.0") {
    const installs: boolean[] = [];
    let checks = 0;
    let answer = () => {};
    const held = new Promise<void>((resolve) => {
      answer = resolve;
    });
    const driver: UpdateDriver = {
      check: async () => {
        checks += 1;
        if (checks === 1) return { version: "0.5.0", commit: COMMIT, available: true };
        await held;
        return { version: second, commit: COMMIT, available: true };
      },
      download: (target) =>
        target.version === "0.5.0" ? Promise.resolve() : new Promise<void>(() => undefined),
      prepare: async () => undefined,
      install: (relaunch) => {
        installs.push(relaunch);
      },
    };
    const updater = createUpdater({
      current: "0.4.2",
      build: "b".repeat(40),
      builtAt: null,
      compatibility: async () => null,
      busy: () => false,
      prepare: async () => undefined,
      driver,
      receipt: { read: () => null, write: () => undefined },
      publish: () => undefined,
    });
    return { updater, installs, answer };
  }

  it("keeps Restart to update while it runs", async () => {
    const { updater, answer } = heldSecondCheck();
    await updater.check();
    expect(readyToInstall(updater.state())).toBe(true);

    const checking = updater.check();
    await aTurn();
    expect(readyToInstall(updater.state())).toBe(true);
    answer();
    await checking;
    expect(readyToInstall(updater.state())).toBe(true);
  });

  it("a Restart pressed meanwhile installs once the check is over", async () => {
    const { updater, installs, answer } = heldSecondCheck();
    await updater.check();
    const checking = updater.check();
    await aTurn();

    const installing = updater.install();
    answer();
    await checking;

    expect(await installing).toBeNull();
    expect(installs).toEqual([true]);
  });

  it("a Restart pressed meanwhile doesn't wait for a newer build's download", async () => {
    const { updater, installs, answer } = heldSecondCheck("0.6.0");
    await updater.check();
    void updater.check();
    await aTurn();

    const installing = updater.install();
    answer();

    expect(await installing).toContain("not ready");
    expect(installs).toEqual([]);
    expect(updater.state()).toMatchObject({ phase: "downloading", latest: "0.6.0" });
  });

  it.each(["0.5.0", "0.6.0"])(
    "a Quit meanwhile saves drafts and quits at once (feed offers %s)",
    async (second) => {
      const { updater, installs, answer } = heldSecondCheck(second);
      await updater.check();
      void updater.check();
      await aTurn();
      const events: string[] = [];
      const gate = coordinateQuit({
        state: updater.state,
        installable: updater.installable,
        install: updater.installOnItsOwn,
        busy: () => false,
        heldBack: updater.heldBack,
        save: async () => {
          events.push("saved");
        },
        quit: () => events.push("quit"),
        show: () => events.push("shown"),
        fail: updater.fail,
        resetQuitting: () => undefined,
      });

      const quitting = gate.beforeQuit({ preventDefault: () => undefined });
      await aTurn();

      expect(events).toEqual(["saved", "quit"]);
      expect(installs).toEqual([]);
      answer();
      await quitting;
    },
  );
});

describe("what's new", () => {
  const NOTES = {
    new: [{ name: "Notes", sentence: "Atlas says what's new." }],
    fixed: [],
    moreFixes: 1,
  };
  const OWN = { new: [], fixed: ["A chat keeps its words."], moreFixes: 0 };
  const updaterWith = ({
    found,
    receipt = null,
  }: {
    found: { version: string; notes: typeof NOTES | null }[];
    receipt?: UpdateReceipt | null;
  }) => {
    const answers = [...found];
    return createUpdater({
      current: "0.4.2",
      build: "b".repeat(40),
      builtAt: null,
      notes: OWN,
      compatibility: async () => null,
      busy: () => false,
      prepare: async () => undefined,
      driver: {
        check: async () => {
          const next = answers.shift();
          if (!next) throw new Error("The release feed is offline.");
          return { ...next, commit: COMMIT, available: true };
        },
        download: async () => undefined,
        prepare: async () => undefined,
        install: () => undefined,
      },
      receipt: { read: () => receipt, write: () => undefined },
      publish: () => undefined,
    });
  };

  it("a newer build's notes come with it, and go when the feed offers one without", async () => {
    const updater = updaterWith({
      found: [
        { version: "0.5.0", notes: NOTES },
        { version: "0.6.0", notes: null },
      ],
    });
    await updater.check();
    expect(updater.state()).toMatchObject({ latest: "0.5.0", latestNotes: NOTES });
    await updater.check();
    expect(updater.state()).toMatchObject({ latest: "0.6.0", latestNotes: null });
  });

  it("this build's own notes are there from the start, for Settings and the first launch", () => {
    expect(updaterWith({ found: [] }).state().currentNotes).toEqual(OWN);
  });

  it("the first launch of a build the updater installed says so; any other launch doesn't", () => {
    const installed = { version: "0.4.2", commit: "b".repeat(40) };
    expect(updaterWith({ found: [], receipt: installed }).state().justUpdated).toBe(true);
    expect(updaterWith({ found: [] }).state().justUpdated).toBe(false);
    const unfinished = { version: "0.5.0", commit: COMMIT };
    expect(updaterWith({ found: [], receipt: unfinished }).state().justUpdated).toBe(false);
  });
});
