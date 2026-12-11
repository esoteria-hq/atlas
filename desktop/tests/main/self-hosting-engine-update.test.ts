// After the app updated itself, a Self-hosted Atlas the installer set up is brought to the app's
// version.
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EngineUpdate, SetUp } from "../../src/shared/self-hosting";
import type { InstallerRunOptions } from "../../src/main/self-hosting/installer";
import {
  engineUpdater,
  type EngineUpdatePorts,
  installDirOf,
  installedHere,
  resolveInstalledHere,
} from "../../src/main/self-hosting/engine-update";
import { loginEnvironment } from "../../src/main/login-environment";

class FakeInstaller {
  runs = 0;
  runOptions: (InstallerRunOptions | undefined)[] = [];
  stops = 0;
  private listeners = new Set<(state: SetUp) => void>();
  private ending: ((state: SetUp) => void) | null = null;

  readonly port: EngineUpdatePorts["installer"] = {
    run: (options) => {
      this.runs += 1;
      this.runOptions.push(options);
      this.tell({ phase: "running", step: null });
      return new Promise<SetUp>((resolve) => {
        this.ending = resolve;
      });
    },
    onChange: (listener) => {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    },
    stopAll: () => {
      this.stops += 1;
      this.ends({ phase: "failed", code: null });
    },
  };

  tell(state: SetUp) {
    for (const listener of [...this.listeners]) listener(state);
  }

  ends(state: SetUp) {
    this.tell(state);
    this.ending?.(state);
    this.ending = null;
  }
}

function world({
  engine = "0.1.9" as string | null,
  app = "0.1.10",
  installed = true,
  updatedFor = null as string | null,
  busyFor = 0,
  silentFor = 0,
  saveFails = false,
  ready,
  onUpdated,
  silentPause,
  busyPause,
}: {
  engine?: string | null;
  app?: string;
  installed?: boolean;
  updatedFor?: string | null;
  busyFor?: number;
  silentFor?: number;
  saveFails?: boolean;
  ready?: () => Promise<void>;
  onUpdated?: () => void;
  silentPause?: () => Promise<void>;
  busyPause?: () => Promise<void>;
} = {}) {
  const installer = new FakeInstaller();
  const kept = { updatedFor, engineReads: 0, pauses: 0 };
  let busyLeft = busyFor;
  let overdue = () => {};
  const ports: EngineUpdatePorts = {
    appVersion: app,
    installedHere: async () => installed,
    engineVersion: async () => {
      kept.engineReads += 1;
      return kept.engineReads > silentFor ? engine : null;
    },
    updatedFor: {
      read: () => kept.updatedFor,
      write: (version) => {
        if (saveFails) throw new Error("ENOSPC: no space left on device");
        kept.updatedFor = version;
      },
    },
    busy: () => busyLeft > 0,
    pause: async () => {
      kept.pauses += 1;
      busyLeft -= 1;
    },
    ...(silentPause !== undefined && { silentPause }),
    ...(busyPause !== undefined && {
      busyPause: async () => {
        busyLeft -= 1;
        await busyPause();
      },
    }),
    ...(ready !== undefined && { ready }),
    ...(onUpdated !== undefined && { onUpdated }),
    overdue: () =>
      new Promise<void>((resolve) => {
        overdue = resolve;
      }),
    installer: installer.port,
    log: () => undefined,
  };
  const update = engineUpdater(ports);
  const seen: EngineUpdate[] = [];
  update.onChange((state) => seen.push(state));
  return { update, installer, kept, seen, tooLong: () => overdue() };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("updating a Self-hosted Atlas after the app updated", () => {
  it("out of date: runs the installer again, follows its steps, then lets the window go on", async () => {
    const { update, installer, kept, seen } = world();

    const ended = update.start();
    await settle();
    expect(installer.runs).toBe(1);
    expect(installer.runOptions).toEqual([{ update: true }]);
    expect(update.state()).toEqual({ phase: "running", to: "0.1.10", step: null });
    installer.tell({ phase: "running", step: "code" });
    expect(update.state()).toEqual({ phase: "running", to: "0.1.10", step: "code" });
    installer.ends({ phase: "done" });

    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
    expect(seen.at(-1)).toEqual({ phase: "updated", to: "0.1.10" });
    expect(kept.updatedFor).toBe("0.1.10");
  });

  it("an update whose Chrome didn't start still counts: the engine is on the new version", async () => {
    const { update, installer, kept } = world();
    const ended = update.start();
    await settle();
    installer.ends({
      phase: "done",
      browser: { says: "Atlas's Chrome didn't start.", command: null },
    });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
    expect(kept.updatedFor).toBe("0.1.10");
  });

  it("up to date, or newer than the app: checks then returns to none without running", async () => {
    for (const engine of ["0.1.10", "0.1.11", "0.2.0"]) {
      const { update, installer, seen } = world({ engine });
      expect(await update.start()).toEqual({ phase: "none" });
      expect(installer.runs).toBe(0);
      expect(seen).toEqual([{ phase: "checking" }, { phase: "none" }]);
    }
  });

  it("emits checking while probing engineVersion(), then moves directly to running or none", async () => {
    let resolveVersion!: (version: string | null) => void;
    const installer = new FakeInstaller();
    const update = engineUpdater({
      appVersion: "0.1.10",
      installedHere: async () => true,
      engineVersion: () =>
        new Promise<string | null>((resolve) => {
          resolveVersion = resolve;
        }),
      updatedFor: { read: () => null, write: () => undefined },
      busy: () => false,
      pause: async () => undefined,
      overdue: () => new Promise<void>(() => undefined),
      installer: installer.port,
      log: () => undefined,
    });
    const seen: EngineUpdate[] = [];
    update.onChange((state) => seen.push(state));

    const ended = update.start();
    await settle();
    expect(update.state()).toEqual({ phase: "checking" });
    expect(seen).toEqual([{ phase: "checking" }]);

    resolveVersion("0.1.9");
    await settle();
    expect(seen.slice(0, 2)).toEqual([
      { phase: "checking" },
      { phase: "running", to: "0.1.10", step: null },
    ]);
    expect(seen.some((s) => s.phase === "none")).toBe(false);
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });

  it("busy: waits until nothing on this computer is working, then runs", async () => {
    const { update, installer, kept, seen } = world({ busyFor: 2 });
    const ended = update.start();
    await settle();
    expect(seen.slice(0, 2)).toEqual([{ phase: "checking" }, { phase: "waiting", to: "0.1.10" }]);
    expect(kept.pauses).toBe(2);
    expect(installer.runs).toBe(1);
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });

  it("a failed run keeps its exit code and the old version; Try again runs it again", async () => {
    const { update, installer, kept } = world();
    const first = update.start();
    await settle();
    installer.ends({ phase: "failed", code: 6 });
    expect(await first).toEqual({ phase: "failed", to: "0.1.10", code: 6 });
    expect(kept.updatedFor).toBeNull();

    const again = update.tryAgain();
    await settle();
    expect(installer.runs).toBe(2);
    expect(installer.runOptions).toEqual([{ update: true }, { update: true }]);
    expect(update.state()).toEqual({ phase: "running", to: "0.1.10", step: null });
    installer.ends({ phase: "done" });
    expect(await again).toEqual({ phase: "updated", to: "0.1.10" });
    expect(kept.updatedFor).toBe("0.1.10");
  });

  it("an app that doesn't say its build fails the update so, never moving the engine quietly", async () => {
    const { update, installer, kept } = world();
    const ended = update.start();
    await settle();
    installer.ends({ phase: "failed", code: null, unstamped: true });
    expect(await ended).toEqual({ phase: "failed", to: "0.1.10", code: null, unstamped: true });
    expect(kept.updatedFor).toBeNull();
  });

  it("Not now after a failure goes on with the Atlas from before", async () => {
    const { update, installer } = world();
    const ended = update.start();
    await settle();
    installer.ends({ phase: "failed", code: 8 });
    await ended;
    update.notNow();
    expect(update.state()).toEqual({ phase: "none" });
    expect(installer.runs).toBe(1);
  });

  it("Try again with nothing failed starts nothing", async () => {
    const { update, installer } = world({ engine: "0.1.10" });
    await update.start();
    expect(await update.tryAgain()).toEqual({ phase: "none" });
    expect(installer.runs).toBe(0);
  });

  it("a run that takes too long is stopped and fails, so the window is never held for good", async () => {
    const { update, installer, tooLong } = world();
    const ended = update.start();
    await settle();
    tooLong();
    expect(await ended).toEqual({ phase: "failed", to: "0.1.10", code: null });
    expect(installer.stops).toBe(1);
  });

  it("a finished run whose version can't be kept still lets the window go on", async () => {
    const { update, installer } = world({ saveFails: true });
    const ended = update.start();
    await settle();
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });

  it("an installer that throws ends failed, never running", async () => {
    const { update, installer } = world();
    installer.port.run = () => Promise.reject(new Error("spawn /bin/bash ENOENT"));
    expect(await update.start()).toEqual({ phase: "failed", to: "0.1.10", code: null });
  });

  it("at login, an engine not answering yet is asked again until it does", async () => {
    const { update, installer, kept } = world({ silentFor: 3 });
    const ended = update.start();
    await settle();
    expect(kept.engineReads).toBe(4);
    expect(installer.runs).toBe(1);
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });

  it("work on this computer that goes on and on: it gives up until the next launch", async () => {
    const { update, installer, kept } = world({ busyFor: Number.POSITIVE_INFINITY });
    expect(await update.start()).toEqual({ phase: "none" });
    expect(installer.runs).toBe(0);
    expect(kept.updatedFor).toBeNull();
  });

  it("a hosted Atlas, or one the installer didn't set up: never asked, never run", async () => {
    const { update, installer, kept } = world({ installed: false });
    expect(await update.start()).toEqual({ phase: "none" });
    expect(kept.engineReads).toBe(0);
    expect(installer.runs).toBe(0);
  });

  it("an engine that never answers is left alone: nothing says it is older", async () => {
    const { update, installer } = world({ engine: null });
    expect(await update.start()).toEqual({ phase: "none" });
    expect(installer.runs).toBe(0);
  });

  it("updated once for this app's version and still behind (its source hasn't the new code yet): not again", async () => {
    const { update, installer, kept, seen } = world({ updatedFor: "0.1.10" });
    expect(await update.start()).toEqual({ phase: "none" });
    expect(installer.runs).toBe(0);
    expect(kept.engineReads).toBe(0);
    expect(seen).toEqual([]);
  });

  it("updated for an older app before: this app's version updates again", async () => {
    const { update, installer } = world({ updatedFor: "0.1.9" });
    const ended = update.start();
    await settle();
    expect(installer.runs).toBe(1);
    installer.ends({ phase: "done" });
    await ended;
  });

  it("awaits ready() before checking busy(), avoiding a false waiting pause at startup", async () => {
    let resolveReady!: () => void;
    let isBusy = true;
    const installer = new FakeInstaller();
    let busyChecks = 0;
    let pauses = 0;
    const update = engineUpdater({
      appVersion: "0.1.10",
      installedHere: async () => true,
      engineVersion: async () => "0.1.9",
      updatedFor: { read: () => null, write: () => undefined },
      ready: () =>
        new Promise<void>((resolve) => {
          resolveReady = () => {
            isBusy = false;
            resolve();
          };
        }),
      busy: () => {
        busyChecks += 1;
        return isBusy;
      },
      pause: async () => {
        pauses += 1;
      },
      overdue: () => new Promise<void>(() => undefined),
      installer: installer.port,
      log: () => undefined,
    });
    const seen: EngineUpdate[] = [];
    update.onChange((state) => seen.push(state));

    const ended = update.start();
    await settle();
    expect(busyChecks).toBe(0);
    expect(installer.runs).toBe(0);
    expect(seen).toEqual([{ phase: "checking" }]);

    resolveReady();
    await settle();
    expect(busyChecks).toBe(1);
    expect(pauses).toBe(0);
    expect(seen.some((s) => s.phase === "waiting")).toBe(false);
    expect(seen.some((s) => s.phase === "none")).toBe(false);
    expect(update.state()).toEqual({ phase: "running", to: "0.1.10", step: null });
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });

  it("calls onUpdated immediately after updatedFor.write on success, and not on failure", async () => {
    const events: string[] = [];
    const installer = new FakeInstaller();
    const update = engineUpdater({
      appVersion: "0.1.10",
      installedHere: async () => true,
      engineVersion: async () => "0.1.9",
      updatedFor: {
        read: () => null,
        write: (version) => events.push(`write:${version}`),
      },
      busy: () => false,
      pause: async () => undefined,
      overdue: () => new Promise<void>(() => undefined),
      installer: installer.port,
      onUpdated: () => events.push("onUpdated"),
      log: () => undefined,
    });

    const failed = update.start();
    await settle();
    installer.ends({ phase: "failed", code: 6 });
    await failed;
    expect(events).toEqual([]);

    const retried = update.tryAgain();
    await settle();
    installer.ends({ phase: "done" });
    expect(await retried).toEqual({ phase: "updated", to: "0.1.10" });
    expect(events).toEqual(["write:0.1.10", "onUpdated"]);
  });

  it("uses silentPause while waiting for the engine and busyPause while waiting for busy to clear", async () => {
    let silentPauses = 0;
    let busyPauses = 0;
    const { update, installer, kept } = world({
      silentFor: 2,
      busyFor: 3,
      silentPause: async () => {
        silentPauses += 1;
      },
      busyPause: async () => {
        busyPauses += 1;
      },
    });

    const ended = update.start();
    await settle();
    expect(silentPauses).toBe(2);
    expect(busyPauses).toBe(3);
    expect(kept.pauses).toBe(0);
    installer.ends({ phase: "done" });
    expect(await ended).toEqual({ phase: "updated", to: "0.1.10" });
  });
});

describe("whether this computer's Atlas is one the installer set up", () => {
  const folders: string[] = [];

  async function removeFolder(folder: string): Promise<void> {
    await vi.waitFor(() => rmSync(folder, { recursive: true, force: true }), {
      timeout: 5_000,
      interval: 100,
    });
  }

  async function removeFolders(paths: string[]): Promise<void> {
    let firstError: unknown;
    for (const folder of paths) {
      try {
        await removeFolder(folder);
      } catch (error) {
        firstError ??= error;
      }
    }
    if (firstError !== undefined) throw firstError;
  }

  afterEach(async () => {
    await removeFolders(folders.splice(0));
  });

  function place({ client, settings }: { client?: object; settings?: string }) {
    const root = mkdtempSync(join(tmpdir(), "atlas-engine-update-"));
    folders.push(root);
    const profile = join(root, ".atlas");
    const installDir = join(root, ".local", "share", "atlas");
    mkdirSync(profile, { recursive: true });
    mkdirSync(installDir, { recursive: true });
    const clientFile = join(profile, "client.json");
    if (client) writeFileSync(clientFile, JSON.stringify(client));
    if (settings !== undefined) {
      writeFileSync(join(installDir, ".atlas-install"), "");
      writeFileSync(join(installDir, "settings"), settings);
    }
    return { clientFile, installDir };
  }
  const SETTINGS = "source=https://github.com/esoteria-hq/atlas\nref=\nport=8700\nbrowser=yes\n";

  it("self-hosted at the installer's own address: yes", () => {
    const here = place({
      client: { server_url: "http://127.0.0.1:8700", token: "t", self_hosted: true },
      settings: SETTINGS,
    });
    expect(installedHere(here)).toBe(true);
  });

  it("at another port the installer remembers: yes", () => {
    const here = place({
      client: { server_url: "http://127.0.0.1:8711", token: "t", self_hosted: true },
      settings: SETTINGS.replace("port=8700", "port=8711"),
    });
    expect(installedHere(here)).toBe(true);
  });

  it("a hosted Atlas, even beside an installed one: no", () => {
    const here = place({
      client: { server_url: "https://atlas.esoteria.ai", token: "t" },
      settings: SETTINGS,
    });
    expect(installedHere(here)).toBe(false);
  });

  it("self-hosted by hand (atlas setup, no installer): no", () => {
    const here = place({
      client: { server_url: "http://127.0.0.1:8700", token: "t", self_hosted: true },
    });
    expect(installedHere(here)).toBe(false);
  });

  it("self-hosted at an address that isn't the installer's engine: no", () => {
    const here = place({
      client: { server_url: "http://127.0.0.1:9123", token: "t", self_hosted: true },
      settings: SETTINGS,
    });
    expect(installedHere(here)).toBe(false);
  });

  it("never set up: no", () => {
    expect(installedHere(place({ settings: SETTINGS }))).toBe(false);
  });

  it("fast-first resolution skips the login shell when the default folder matches", async () => {
    const root = mkdtempSync(join(tmpdir(), "atlas-engine-update-"));
    folders.push(root);
    const profile = join(root, ".atlas");
    const defaultDir = join(root, ".local", "share", "atlas");
    mkdirSync(profile, { recursive: true });
    mkdirSync(defaultDir, { recursive: true });
    const clientFile = join(profile, "client.json");
    writeFileSync(
      clientFile,
      JSON.stringify({ server_url: "http://127.0.0.1:8700", token: "t", self_hosted: true }),
    );
    writeFileSync(join(defaultDir, ".atlas-install"), "");
    writeFileSync(join(defaultDir, "settings"), SETTINGS);
    const loginEnv = vi.fn(async () => ({}));

    const result = await resolveInstalledHere({
      clientFile,
      env: {},
      home: root,
      platform: "darwin",
      loginEnv,
    });

    expect(result).toBe(true);
    expect(loginEnv).not.toHaveBeenCalled();
  });

  it("fast-first resolution skips the login shell for a hosted Atlas", async () => {
    const here = place({
      client: { server_url: "https://atlas.esoteria.ai", token: "t" },
      settings: SETTINGS,
    });
    const loginEnv = vi.fn(async () => ({ ATLAS_INSTALL_DIR: here.installDir }));

    const result = await resolveInstalledHere({
      clientFile: here.clientFile,
      env: {},
      home: tmpdir(),
      platform: "darwin",
      loginEnv,
    });

    expect(result).toBe(false);
    expect(loginEnv).not.toHaveBeenCalled();
  });

  it("falls back to the login shell when ATLAS_INSTALL_DIR is only set there", async () => {
    const root = mkdtempSync(join(tmpdir(), "atlas-engine-update-"));
    folders.push(root);
    const profile = join(root, ".atlas");
    const customDir = join(root, "custom-atlas");
    mkdirSync(profile, { recursive: true });
    mkdirSync(customDir, { recursive: true });
    const clientFile = join(profile, "client.json");
    writeFileSync(
      clientFile,
      JSON.stringify({ server_url: "http://127.0.0.1:8700", token: "t", self_hosted: true }),
    );
    writeFileSync(join(customDir, ".atlas-install"), "");
    writeFileSync(join(customDir, "settings"), SETTINGS);
    const loginEnv = vi.fn(async () => ({ ATLAS_INSTALL_DIR: customDir }));

    const result = await resolveInstalledHere({
      clientFile,
      env: {},
      home: root,
      platform: "darwin",
      loginEnv,
    });

    expect(result).toBe(true);
    expect(loginEnv).toHaveBeenCalledTimes(1);
  });

  it.skipIf(process.platform === "win32")(
    "a stalled login shell falls back to the app's own environment after its timeout",
    async () => {
      const fallback = { PATH: "/usr/bin:/bin", ONLY: "fallback" };
      const stalledShell = () => ({ program: "/bin/sh", args: ["-c", "sleep 30"] });
      const started = Date.now();

      const env = await loginEnvironment(stalledShell, fallback, "/", 100);

      expect(env).toBe(fallback);
      expect(Date.now() - started).toBeLessThan(3_000);
    },
  );
});

describe("where the installer keeps Atlas's code on each computer", () => {
  it("on a Mac or Linux, the user's data folder, or the place ATLAS_INSTALL_DIR names", () => {
    expect(installDirOf({}, "/home/ada", "linux")).toBe("/home/ada/.local/share/atlas");
    expect(installDirOf({ XDG_DATA_HOME: "/data" }, "/home/ada", "linux")).toBe("/data/atlas");
    expect(installDirOf({ ATLAS_INSTALL_DIR: "/opt/atlas" }, "/Users/ada", "darwin")).toBe(
      "/opt/atlas",
    );
  });

  it("on Windows, atlas in the user's local app data, or the place ATLAS_INSTALL_DIR names", () => {
    expect(
      installDirOf({ LOCALAPPDATA: "C:\\Users\\ada\\AppData\\Local" }, "C:\\Users\\ada", "win32"),
    ).toBe("C:\\Users\\ada\\AppData\\Local\\atlas");
    expect(installDirOf({}, "C:\\Users\\ada", "win32")).toBe(
      "C:\\Users\\ada\\AppData\\Local\\atlas",
    );
    expect(
      installDirOf(
        { LOCALAPPDATA: "C:\\Users\\ada\\AppData\\Local", ATLAS_INSTALL_DIR: "D:\\atlas" },
        "C:\\Users\\ada",
        "win32",
      ),
    ).toBe("D:\\atlas");
  });
});

describe("initial checking state before start() runs", () => {
  it("reports checking immediately when initialChecking is true so the renderer holds its first socket", () => {
    const { updater } = world({});
    expect(updater.state()).toEqual({ phase: "none" });
    const gated = engineUpdater({
      appVersion: "0.1.14",
      installedHere: async () => true,
      engineVersion: async () => "0.1.13",
      updatedFor: { read: () => null, write: () => undefined },
      busy: () => false,
      overdue: () => new Promise(() => undefined),
      installer: new FakeInstaller().port,
      log: () => undefined,
      initialChecking: true,
    });
    expect(gated.state()).toEqual({ phase: "checking" });
  });
});
