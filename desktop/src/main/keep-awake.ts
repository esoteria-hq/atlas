// Keep Mac awake while plugged in: while the user chose it, the profile connects to a Self-hosted
// Atlas on this Mac and the Mac runs on power, Atlas holds off the Mac's idle sleep with
// Electron's prevent-app-suspension, which still lets the display sleep and leaves the user's own
// Sleep and a closed lid to macOS. Going on battery, switching it off, quitting or connecting to
// an engine elsewhere lets go at once; plugging in again holds again.
import { type FSWatcher, mkdirSync, watch } from "node:fs";
import { basename, dirname } from "node:path";
import { powerMonitor, powerSaveBlocker } from "electron";
import { readConnection } from "./connection";
import { readKeepAwake, writeKeepAwake } from "./desktop-state";

export interface KeepAwake {
  /** Whether the menu offers the choice: a Mac whose profile connects to a Self-hosted Atlas on
   * this Mac. Read from client.json on every ask. */
  offered(): boolean;
  /** The user's choice as kept in this profile; false until they choose it. */
  chosen(): boolean;
  /** Keeps the user's choice in the profile, then holds or lets go at once. */
  choose(on: boolean): void;
  /** Lets go and stops listening, for good: Atlas quitting. Calling it again does nothing. */
  stop(): void;
}

/** Why Atlas holds off idle sleep now, or why it doesn't. */
type Reason = "plugged in" | "not chosen" | "on battery" | "engine not on this Mac" | "quitting";

const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]"]);

/** Whether `clientFile` names a Self-hosted Atlas at this computer's own address. */
export function engineRunsHere(clientFile: string): boolean {
  const connection = readConnection(clientFile);
  if (connection?.selfHosted !== true) return false;
  return LOOPBACK.has(URL.parse(connection.serverUrl)?.hostname ?? "");
}

/** Starts following the Mac's power source and the profile's engine (its client.json and
 * desktop-state.json, as their owners name them); holds at once when the kept choice, the engine
 * and the power source say so. */
export function keepAwakeWhilePluggedIn({
  clientFile,
  stateFile,
  platform,
  log,
}: {
  clientFile: string;
  stateFile: string;
  platform: NodeJS.Platform;
  log: (line: string) => void;
}): KeepAwake {
  let chosen = readKeepAwake(stateFile);
  let quitting = false;
  let held: number | null = null;

  const offered = () => platform === "darwin" && engineRunsHere(clientFile);
  const reason = (): Reason => {
    if (quitting) return "quitting";
    if (!chosen) return "not chosen";
    if (!offered()) return "engine not on this Mac";
    if (powerMonitor.isOnBatteryPower()) return "on battery";
    return "plugged in";
  };
  const apply = () => {
    const why = reason();
    if (why === "plugged in" && held === null) {
      held = powerSaveBlocker.start("prevent-app-suspension");
      log("[keep-awake] holding off idle sleep: plugged in");
    } else if (why !== "plugged in" && held !== null) {
      powerSaveBlocker.stop(held);
      held = null;
      log(`[keep-awake] let idle sleep back: ${why}`);
    }
  };

  powerMonitor.on("on-ac", apply);
  powerMonitor.on("on-battery", apply);
  const engineFile = platform === "darwin" ? watchEngine(clientFile, apply, log) : null;
  apply();

  return {
    offered,
    chosen: () => chosen,
    choose: (on) => {
      if (quitting) return;
      chosen = on;
      writeKeepAwake(on, stateFile);
      apply();
    },
    stop: () => {
      quitting = true;
      apply();
      powerMonitor.off("on-ac", apply);
      powerMonitor.off("on-battery", apply);
      engineFile?.close();
    },
  };
}

/** Calls `changed` whenever `clientFile` may have changed. The installer and a sign-in swap a
 * whole new file in, so it watches the folder, not the file. Null when it can't watch: the
 * choice then follows the engine at the next power change or choice. */
function watchEngine(
  clientFile: string,
  changed: () => void,
  log: (line: string) => void,
): FSWatcher | null {
  try {
    const folder = dirname(clientFile);
    mkdirSync(folder, { recursive: true });
    const watcher = watch(folder, (_event, name) => {
      if (name === null || name === basename(clientFile)) changed();
    });
    watcher.on("error", (error) => log(`[keep-awake] stopped following the engine: ${error}`));
    return watcher;
  } catch (error) {
    log(`[keep-awake] can't follow the engine: ${String(error)}`);
    return null;
  }
}
