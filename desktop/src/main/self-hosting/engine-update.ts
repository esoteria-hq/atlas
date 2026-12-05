// Bringing a Self-hosted Atlas up to this app's version after the app updated itself
// (docs/adr/2026-12-01-an-updated-mac-app-updates-the-self-hosted-atlas-it-runs-on.md). As main
// starts, it asks the engine the installer set up for its version; one older than the app is
// updated by running the app's own installer again, as a person reruns the one-line install, once
// nothing on this computer is working (Dictate, Compose, a recording, Device work). The rerun keeps
// the profile, its keys and Atlas's Chrome; the engine's runs yield to the restart as they do to a
// deploy. A failed run keeps its exit code for the window and leaves the next launch to try again;
// a finished one is remembered for this app's version.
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
/** How many pauses an engine not answering yet is waited for: at login the app often starts
 * first. */
const MOST_SILENT_PAUSES = 24;
/** How many pauses work on this computer is waited for before the update is left to the next
 * launch, so it never holds the window long after the user started working. */
const MOST_BUSY_PAUSES = 120;

export interface EngineUpdatePorts {
  /** This app's version. */
  readonly appVersion: string;
  /** Whether this computer's Atlas is one the installer set up and the app connects to
   * (`installedHere`). */
  installedHere(): Promise<boolean>;
  /** The version the engine says it runs, or null when it doesn't answer. */
  engineVersion(): Promise<string | null>;
  /** The app version an update last finished for. */
  readonly updatedFor: { read(): string | null; write(version: string): void };
  /** Whether something on this computer is working that an engine restart would cut short. */
  busy(): boolean;
  /** Waits a while before the engine or `busy` is asked again. */
  pause(): Promise<void>;
  /** Resolves once a run has gone on too long (a stalled download), and it is stopped. */
  overdue(): Promise<void>;
  /** The app's installer, shared with the first launch: one run at a time. */
  readonly installer: Pick<Installer, "run" | "onChange" | "stopAll">;
  log(line: string): void;
}

export interface EngineUpdater {
  state(): EngineUpdate;
  /** Each change of `state()`; returns the unsubscribe. */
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
  let state: EngineUpdate = { phase: "none" };
  const listeners = new Set<(state: EngineUpdate) => void>();
  const move = (next: EngineUpdate) => {
    state = next;
    for (const listener of [...listeners]) listener(next);
  };
  const to = ports.appVersion;

  /** Remembers the update finished for this version; a profile it can't write to only means the
   * next launch asks the engine again. */
  const keep = () => {
    try {
      ports.updatedFor.write(to);
    } catch (error) {
      ports.log(`[self-hosting] couldn't keep that Atlas is updated for ${to}: ${String(error)}`);
    }
  };

  /** The engine's version, asked again for a while when it doesn't answer yet. */
  const engineVersion = async (): Promise<string | null> => {
    for (let pauses = 0; ; pauses += 1) {
      const version = await ports.engineVersion();
      if (version !== null || pauses === MOST_SILENT_PAUSES) return version;
      await ports.pause();
    }
  };

  /** Runs the installer once nothing is working; always ends none or failed. */
  const update = async (): Promise<EngineUpdate> => {
    for (let pauses = 0; ports.busy(); pauses += 1) {
      if (pauses === MOST_BUSY_PAUSES) {
        ports.log(
          "[self-hosting] work on this computer went on; updating Atlas waits for a launch",
        );
        move({ phase: "none" });
        return state;
      }
      if (state.phase !== "waiting") move({ phase: "waiting", to });
      await ports.pause();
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
      .run()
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
      move({ phase: "none" });
    } else {
      const code = ended.phase === "failed" ? ended.code : null;
      ports.log(`[self-hosting] updating Atlas on this computer failed (${String(code)})`);
      move({ phase: "failed", to, code });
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
      if (!(await ports.installedHere())) return state;
      const engine = await engineVersion();
      if (engine === null || !isDesktopVersion(engine) || !versionLess(engine, to)) return state;
      if (ports.updatedFor.read() === to) {
        ports.log(`[self-hosting] Atlas on this computer is ${engine}, already updated for ${to}`);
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
