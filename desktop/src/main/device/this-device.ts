// This computer as a Device on the device line: its id, made once, the apps the user switched on
// here, the folders they switched off for Files and whether the cloud computer's browsing goes
// through this Mac (off until switched on), kept in ~/.atlas/device.json; and its name as the user
// knows it. A new Mac starts with Files on and Desktop, Documents and Downloads in (iCloud Drive out until
// the user switches it in, which asks macOS for it), so the LLM wiki's first fill begins
// once the user lets Atlas into the folders (macOS asks for each, only at the user's own press:
// onboarding's Your files, or switching Files on), and with Glances on: a Mac kept before
// Glances started on gets it switched on once (`glances_defaulted`), so one the user turned off
// later stays off.
import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { hostname } from "node:os";
import { dirname, join } from "node:path";
import type { DeviceConnector, DeviceHello, DevicePlatform } from "../../contract/generated";
import { MAC_FOLDERS, type MacFolder } from "../../preload/bridge";
import { isRecord, readJson } from "../../shared/narrow";
import { atlasHome } from "../atlas-home";
import { thisDeviceEdge } from "../../preload/edges/connection";
import { answer } from "../answer";

export interface ThisDevice {
  deviceId: string;
  connectors: DeviceConnector[];
  /** Files reads every folder but these. */
  foldersOff: MacFolder[];
  obsidianVault?: string;
  /** The cloud computer's browsing goes through this Mac (mac-route/line.ts). */
  macRoute: boolean;
  /** Glances was switched on here once, as every Mac starts; never again after. */
  glancesDefaulted: boolean;
}

const PATH = join(atlasHome(), "device.json");
const CONNECTORS: readonly DeviceConnector[] = [
  "apple_notes",
  "imessage",
  "mac_files",
  "mac_commands",
  "mac_apps",
  "obsidian",
  "mac_glances",
];

/** This Device as remembered; a computer with no id yet (or an unreadable file) gets a new one,
 * written at once so it stays the same Device: on a Mac, with Files on. */
export function readThisDevice(
  path = PATH,
  newId: () => string = randomUUID,
  platform = process.platform,
): ThisDevice {
  const kept = readKept(path);
  if (kept) return platform === "darwin" ? withGlancesOnce(kept, path) : kept;
  const made: ThisDevice = {
    deviceId: newId(),
    connectors: platform === "darwin" ? ["mac_files", "mac_glances"] : [],
    // Desktop, Documents and Downloads are what onboarding's Your files asks macOS for.
    foldersOff: platform === "darwin" ? ["icloud_drive"] : [],
    macRoute: false,
    glancesDefaulted: platform === "darwin",
  };
  try {
    writeThisDevice(made, path);
  } catch {
    // Kept for this launch only; the next launch makes another.
  }
  return made;
}

/** A Mac kept before Glances started on: switched on now, once, and written so it stays the user's
 * after. */
function withGlancesOnce(kept: ThisDevice, path: string): ThisDevice {
  if (kept.glancesDefaulted) return kept;
  const connectors: DeviceConnector[] = kept.connectors.includes("mac_glances")
    ? kept.connectors
    : [...kept.connectors, "mac_glances"];
  const now = { ...kept, connectors, glancesDefaulted: true };
  try {
    writeThisDevice(now, path);
  } catch {
    // Switched on for this launch; the next launch tries the write again.
  }
  return now;
}

/** What this Device says in its hello. `mac_route` only when on: an engine older than the Mac
 * route refuses a hello with a field it doesn't know, so a Mac with the switch off still reaches
 * it (the server deploys before the desktop that says it). `files_open`, so, only with Files on:
 * the folders left in for it that `opens` finds Atlas may open now. */
export function helloOf(
  device: ThisDevice,
  said: Pick<DeviceHello, "name" | "platform" | "timezone">,
  opens: (folder: MacFolder) => boolean,
): Omit<DeviceHello, "type"> {
  const files = device.connectors.includes("mac_files");
  const open = () => MAC_FOLDERS.filter((f) => !device.foldersOff.includes(f) && opens(f));
  return {
    device_id: device.deviceId,
    ...said,
    connectors: device.connectors,
    ...(device.macRoute ? { mac_route: true } : {}),
    ...(files ? { files_open: open() } : {}),
  };
}

/** This Device as device.json keeps it, or null when it has no id or can't be read. */
function readKept(path: string): ThisDevice | null {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return null;
  }
  if (!isRecord(raw)) return null;
  const id = raw["device_id"];
  if (typeof id !== "string" || !id) return null;
  return {
    deviceId: id,
    obsidianVault: typeof raw["obsidian_vault"] === "string" ? raw["obsidian_vault"] : undefined,
    connectors: known(raw["connectors"], CONNECTORS),
    foldersOff: known(raw["folders_off"], MAC_FOLDERS),
    macRoute: raw["mac_route"] === true,
    glancesDefaulted: raw["glances_defaulted"] === true,
  };
}

/** The names in a list read back that this app knows. */
function known<T extends string>(list: unknown, names: readonly T[]): T[] {
  const isKnown = (name: unknown): name is T => names.some((known) => known === name);
  return Array.isArray(list) ? list.filter(isKnown) : [];
}

export function writeThisDevice(device: ThisDevice, path = PATH): void {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(
    path,
    JSON.stringify(
      {
        device_id: device.deviceId,
        obsidian_vault: device.obsidianVault,
        connectors: device.connectors,
        folders_off: device.foldersOff,
        mac_route: device.macRoute,
        glances_defaulted: device.glancesDefaulted,
      },
      null,
      2,
    ),
  );
}

/** What kind of computer this is, as its hello tells the engine. */
export function platformSaid(platform: string = process.platform): DevicePlatform {
  return platform === "darwin" ? "macos" : platform === "linux" ? "linux" : "windows";
}

/** The computer's name as the rep set it (a Mac's Sharing name), else its host name. */
export function computerName(platform = process.platform): Promise<string> {
  if (platform !== "darwin") return Promise.resolve(hostname());
  return new Promise((resolve) => {
    execFile(
      "/usr/sbin/scutil",
      ["--get", "ComputerName"],
      { windowsHide: true },
      (error, stdout) => {
        resolve(!error && stdout.trim() ? stdout.trim() : hostname());
      },
    );
  });
}

/** window.atlas.thisDevice (preload/edges/connection.ts). */
export function answerThisDevice(): void {
  answer(thisDeviceEdge, { thisDevice: () => readThisDevice().deviceId });
}
