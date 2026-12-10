// This computer as a Device on the device line: its id, the apps switched on here and Files'
// folders, kept in ~/.atlas/device.json; and its name as the user knows it.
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
  "apple_mail",
  "imessage",
  "mac_contacts",
  "mac_files",
  "mac_commands",
  "mac_apps",
  "mac_screen_control",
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

/** What this Device says in its hello: `mac_route` only when on, as an engine older than the Mac
 * route refuses a field it doesn't know; `files_open` only with Files on. */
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
    ...(typeof raw["obsidian_vault"] === "string" && { obsidianVault: raw["obsidian_vault"] }),
    connectors: known(raw["connectors"], CONNECTORS),
    foldersOff: known(raw["folders_off"], MAC_FOLDERS),
    macRoute: raw["mac_route"] === true,
    glancesDefaulted: raw["glances_defaulted"] === true,
  };
}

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

export function platformSaid(platform: string = process.platform): DevicePlatform {
  return platform === "darwin" ? "macos" : platform === "linux" ? "linux" : "windows";
}

/** The computer's name as the user set it (a Mac's Sharing name), else its host name. */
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

export function answerThisDevice(): void {
  answer(thisDeviceEdge, { thisDevice: () => readThisDevice().deviceId });
}
