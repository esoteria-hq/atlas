// Bringing a Self-hosted Atlas up to this app's version after the app updated itself, by running
// the
// app's installer again once nothing on this computer is working
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md).
import { mkdirSync, readFileSync, renameSync, statSync, writeFileSync } from "node:fs";
import { join, posix, win32 } from "node:path";
import { isDesktopVersion } from "../../shared/client-version";
import { isRecord, readJson } from "../../shared/narrow";
import type { EngineUpdate, SetUp } from "../../shared/self-hosting";
import { readConnection } from "../connection";
import { versionLess } from "../updater";
import type { Installer } from "./installer";

/** The installer's own port when its settings name none (scripts/install.sh, DEFAULT_PORT). */
const INSTALLER_PORT = "8700";
const SILENT_PAUSE_MS = 1_000;
/** How many pauses an engine not answering yet is waited for: at login the app often starts
 * first. */
const MOST_SILENT_PAUSES = 120;
const BUSY_PAUSE_MS = 500;
/** How many pauses work on this computer is waited for before the update is left to the next
 * launch, so it never holds the window long after the user started working. */
const MOST_BUSY_PAUSES = 1_200;

export interface EngineUpdatePorts {
  readonly appVersion: string;
  /** Whether this computer's Atlas is one the installer set up and the app connects to
   * (`installedHere`). */
  installedHere(): Promise<boolean>;
  /** The version the engine says it runs, or null when it doesn't answer. */
  engineVersion(): Promise<string | null>;
  /** The app version an update last finished for. */
  readonly updatedFor: { read(): string | null; write(version: string): void };
  /** Awaited before the first `busy` check, so startup subsystems have finished wiring. */
  ready?(): Promise<void>;
  /** Whether something on this computer is working that an engine restart would cut short. */
  busy(): boolean;
  /** Waits a while before the engine or `busy` is asked again (fallback when `silentPause` or
   * `busyPause` is omitted). */
  pause?(): Promise<void>;
  /** Waits before polling an engine that hasn't answered yet. */
  silentPause?(): Promise<void>;
  busyPause?(): Promise<void>;
  /** Resolves once a run has gone on too long (a stalled download), and it is stopped. */
  overdue(): Promise<void>;
  /** The app's installer, shared with the first launch: one run at a time. */
  readonly installer: Pick<Installer, "run" | "onChange" | "stopAll">;
  /** Called immediately after an update finishes and its version is recorded. */
  onUpdated?(): void;
  /** Starts in `"checking"` before `start()` runs when a fast sync check sees a local engine
   * installed here for an earlier version, so the window holds its first socket during the swap. */
  readonly initialChecking?: boolean;
  log(line: string): void;
}

export interface EngineUpdater {
  state(): EngineUpdate;
  onChange(listener: (state: EngineUpdate) => void): () => void;
  /** Looks whether the engine is older than the app (asking again for a while when it doesn't
   * answer yet) and updates it if so; resolves with how it ended. */
  start(): Promise<EngineUpdate>;
  /** The window's Try again on a failed update; nothing when none failed. */
  tryAgain(): Promise<EngineUpdate>;
  /** The window's Not now on a failed update: Atlas goes on as it is until the next launch. */
  notNow(): void;
}

export function engineUpdater(ports: EngineUpdatePorts): EngineUpdater {
  let state: EngineUpdate = ports.initialChecking ? { phase: "checking" } : { phase: "none" };
  const listeners = new Set<(state: EngineUpdate) => void>();
  const move = (next: EngineUpdate) => {
    state = next;
    for (const listener of [...listeners]) listener(next);
  };
  const to = ports.appVersion;

  const keep = () => {
    try {
      ports.updatedFor.write(to);
    } catch (error) {
      ports.log(`[self-hosting] couldn't keep that Atlas is updated for ${to}: ${String(error)}`);
    }
  };

  const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
  const silentPause = () => (ports.silentPause ?? ports.pause)?.() ?? sleep(SILENT_PAUSE_MS);
  const busyPause = () => (ports.busyPause ?? ports.pause)?.() ?? sleep(BUSY_PAUSE_MS);

  const engineVersion = async (): Promise<string | null> => {
    for (let pauses = 0; ; pauses += 1) {
      const version = await ports.engineVersion();
      if (version !== null || pauses === MOST_SILENT_PAUSES) return version;
      await silentPause();
    }
  };

  const update = async (): Promise<EngineUpdate> => {
    if (ports.ready) {
      await ports.ready().catch((error: unknown) => {
        ports.log(`[self-hosting] startup readiness wait failed: ${String(error)}`);
      });
    }
    for (let pauses = 0; ports.busy(); pauses += 1) {
      if (pauses === MOST_BUSY_PAUSES) {
        ports.log(
          "[self-hosting] work on this computer went on; updating Atlas waits for a launch",
        );
        move({ phase: "none" });
        return state;
      }
      if (state.phase !== "waiting") move({ phase: "waiting", to });
      await busyPause();
    }
    move({ phase: "running", to, step: null });
    const following = ports.installer.onChange((setUp: SetUp) => {
      if (setUp.phase === "running" && state.phase === "running")
        move({ phase: "running", to, step: setUp.step });
    });
    let running = true;
    void ports.overdue().then(() => {
      if (!running) return;
      ports.log("[self-hosting] updating Atlas on this computer took too long; stopping it");
      ports.installer.stopAll();
    });
    const ended: SetUp = await ports.installer
      .run({ update: true })
      .catch((error: unknown) => {
        ports.log(`[self-hosting] the installer didn't run: ${String(error)}`);
        return { phase: "failed" as const, code: null };
      })
      .finally(() => {
        running = false;
        following();
      });
    if (ended.phase === "done") {
      ports.log(`[self-hosting] Atlas on this computer is updated for ${to}`);
      keep();
      move({ phase: "updated", to });
      ports.onUpdated?.();
    } else {
      const code = ended.phase === "failed" ? ended.code : null;
      ports.log(`[self-hosting] updating Atlas on this computer failed (${String(code)})`);
      const unstamped = ended.phase === "failed" && ended.unstamped;
      move({ phase: "failed", to, code, ...(unstamped && { unstamped }) });
    }
    return state;
  };

  return {
    state: () => state,
    onChange: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    start: async () => {
      if (!(await ports.installedHere())) {
        if (state.phase !== "none") move({ phase: "none" });
        return state;
      }
      if (ports.updatedFor.read() === to) {
        ports.log(`[self-hosting] Atlas on this computer was already updated for ${to}`);
        if (state.phase !== "none") move({ phase: "none" });
        return state;
      }
      move({ phase: "checking" });
      const engine = await engineVersion();
      if (engine === null || !isDesktopVersion(engine) || !versionLess(engine, to)) {
        move({ phase: "none" });
        return state;
      }
      ports.log(`[self-hosting] Atlas on this computer is ${engine}; updating it for ${to}`);
      return update();
    },
    tryAgain: () => (state.phase === "failed" ? update() : Promise.resolve(state)),
    notNow: () => {
      if (state.phase === "failed") move({ phase: "none" });
    },
  };
}

/** Whether the app connects to the engine the installer keeps running: `client.json` says it is
 * self-hosted, and at the address of the installer's own engine (127.0.0.1 at the port its
 * settings remember). A hosted Atlas, an engine set up by hand and a verify run are none. */
export function installedHere({
  clientFile,
  installDir,
}: {
  clientFile: string;
  installDir: string;
}): boolean {
  const connection = readConnection(clientFile);
  if (!connection?.selfHosted) return false;
  let settings: string;
  try {
    statSync(join(installDir, ".atlas-install"));
    settings = readFileSync(join(installDir, "settings"), "utf8");
  } catch {
    return false;
  }
  const port = /^port=(\d+)$/m.exec(settings)?.[1] ?? INSTALLER_PORT;
  return connection.serverUrl === `http://127.0.0.1:${port}`;
}

/** Fast-first check for whether this computer's Atlas was set up by the installer: checks the
 * default or process-environment install folder synchronously first, and only asks the slow login
 * shell when `client.json` is self-hosted and the fast check did not match. */
export async function resolveInstalledHere({
  clientFile,
  env,
  home,
  platform,
  loginEnv,
}: {
  clientFile: string;
  env: Readonly<Record<string, string | undefined>>;
  home: string;
  platform: NodeJS.Platform;
  loginEnv: () => Promise<Readonly<Record<string, string | undefined>>>;
}): Promise<boolean> {
  if (!readConnection(clientFile)?.selfHosted) return false;
  const fastDir = installDirOf(env, home, platform);
  if (installedHere({ clientFile, installDir: fastDir })) return true;
  if (platform === "win32") return false;
  const slowDir = installDirOf(await loginEnv(), home, platform);
  if (slowDir === fastDir) return false;
  return installedHere({ clientFile, installDir: slowDir });
}

/** Where the installer keeps Atlas's code and settings, as it finds the place itself: install.sh
 * in the user's data folder, install.ps1 in their local app data. */
export function installDirOf(
  env: Readonly<Record<string, string | undefined>>,
  home: string,
  platform: NodeJS.Platform,
) {
  if (env["ATLAS_INSTALL_DIR"]) return env["ATLAS_INSTALL_DIR"];
  if (platform === "win32")
    return win32.join(env["LOCALAPPDATA"] || win32.join(home, "AppData", "Local"), "atlas");
  return posix.join(env["XDG_DATA_HOME"] || posix.join(home, ".local", "share"), "atlas");
}

/** The app version an update last finished for, kept in the profile beside the app's own update
 * receipt. */
export function updatedForFile(home: string): EngineUpdatePorts["updatedFor"] {
  const path = join(home, "engine-update.json");
  return {
    read: () => {
      try {
        const kept = readJson(readFileSync(path, "utf8"));
        return isRecord(kept) && typeof kept["updated_for"] === "string"
          ? kept["updated_for"]
          : null;
      } catch {
        return null;
      }
    },
    write: (version) => {
      mkdirSync(home, { recursive: true, mode: 0o700 });
      writeFileSync(path + ".tmp", JSON.stringify({ updated_for: version }), { mode: 0o600 });
      renameSync(path + ".tmp", path);
    },
  };
}
