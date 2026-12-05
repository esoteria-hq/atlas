// The system's side of Atlas's permissions: the ports grants.ts reads and asks through (macOS or
// Windows, the helper, clearing a switch an older Atlas left, Files' folders, Full Disk Access, and
// Automation's Apple events), and the globe key's "Press 🌐 key to" setting, read and set to Do Nothing when the
// user asks (old Atlas main/fn-usage.ts): the tap only listens, so whatever that setting does
// happens on every fn press too. Nothing here asks for a permission on its own: only the user's
// press does.
import { execFile } from "node:child_process";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { app, shell } from "electron";
import { MAC_FOLDERS, type GrantState, type MacFolder } from "../preload/bridge";
import { readThisDevice } from "./device/this-device";
import { folderAsked, foldersOpen, fullDiskAccess } from "./full-disk-access";
import { folderState } from "./mac-files/folders";
import type { ClearableGrant, GrantPorts, HelperSwitch } from "./grants";
import { grantsNow, type Helper } from "./helper";
import { askMicrophone, microphoneStatus } from "./mic-ask";

/** `tccutil`'s name for each switch Atlas may clear. */
const TCC_SERVICE: Record<ClearableGrant, string> = {
  accessibility: "Accessibility",
  input_monitoring: "ListenEvent",
  screen_recording: "ScreenCapture",
  meeting_audio: "AudioCapture",
  full_disk_access: "SystemPolicyAllFiles",
};

/** A prompt waits for the user; past this the ask gives up and the window reads again. */
const AUTOMATION_ASK_MS = 125_000;
const SYSTEM_EVENTS_START_MS = 1_500;

/** The helper's switches read off this launch, across every set of ports main makes. */
const readOffThisLaunch = new Set<HelperSwitch>();

export function systemGrantPorts(helper: Helper): GrantPorts {
  return {
    platform: process.platform,
    micStatus: microphoneStatus,
    askMic: async () => {
      await askMicrophone();
    },
    helper,
    grantsNow,
    openExternal: (url) => shell.openExternal(url),
    clearSwitch,
    fullDiskAccess,
    folders: folderGrants(homedir(), () =>
      MAC_FOLDERS.filter((folder) => !readThisDevice().foldersOff.includes(folder)),
    ),
    wait: (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
    startSystemEvents,
    askAutomation,
    readOff: readOffThisLaunch,
  };
}

/** Files' folders as one permission: `leftIn` are those the user leaves in for Files. A folder
 * that isn't on this Mac (iCloud Drive never set up) has nothing to refuse. */
export function folderGrants(
  home: string,
  leftIn: () => readonly MacFolder[],
  mayOpen: (folder: MacFolder) => boolean = foldersOpen,
  asked: (folders: readonly MacFolder[]) => void = folderAsked,
): GrantPorts["folders"] {
  const look = (folder: MacFolder) => folderState({ home, folder, mayOpen });
  return {
    async state(): Promise<GrantState> {
      const folders = leftIn();
      if (folders.some((folder) => !mayOpen(folder))) return "prompt";
      const states = await Promise.all(folders.map(look));
      return states.includes("needs_permission") ? "denied" : "granted";
    },
    async ask() {
      const folders = leftIn();
      asked(folders);
      for (const folder of folders) await look(folder);
    },
  };
}

/** `tccutil reset <service>` for this app's own bundle id, read from its Info.plist. Only a
 * packaged Mac app: a development build runs as Electron, whose switches are the developer's. */
function clearSwitch(key: ClearableGrant): Promise<void> {
  if (process.platform !== "darwin" || !app.isPackaged) return Promise.resolve();
  const info = join(dirname(process.execPath), "..", "Info.plist");
  return new Promise((resolve) => {
    execFile(
      "plutil",
      ["-extract", "CFBundleIdentifier", "raw", "-o", "-", info],
      { windowsHide: true },
      (error, id) => {
        const bundleId = id.trim();
        if (error || !bundleId) return resolve();
        execFile("tccutil", ["reset", TCC_SERVICE[key], bundleId], { windowsHide: true }, () =>
          resolve(),
        );
      },
    );
  });
}

function startSystemEvents(): Promise<void> {
  return new Promise((resolve) => {
    execFile(
      "/usr/bin/open",
      ["-g", "-j", "-b", "com.apple.systemevents"],
      { windowsHide: true },
      () => {
        setTimeout(resolve, SYSTEM_EVENTS_START_MS);
      },
    );
  });
}

/** System Events is asked for its processes, a browser for its windows: each is an Apple event,
 * the only thing that brings up macOS's Automation prompt. A browser not running is left alone. */
function askAutomation(bundleId: string): Promise<void> {
  const script =
    bundleId === "com.apple.systemevents"
      ? `tell application id "${bundleId}" to count processes`
      : `if application id "${bundleId}" is running then tell application id "${bundleId}" to count windows`;
  return new Promise((resolve) => {
    execFile(
      "/usr/bin/osascript",
      ["-e", script],
      { timeout: AUTOMATION_ASK_MS, windowsHide: true },
      () => resolve(),
    );
  });
}

const GLOBE_KEY = ["com.apple.HIToolbox", "AppleFnUsageType"];

/** `AppleFnUsageType`: 0 is Do Nothing; null, unset, is macOS's default (not Do Nothing). Off a
 * Mac, 0: there is no such setting to clash with. */
export function readGlobeKey(): Promise<number | null> {
  if (process.platform !== "darwin") return Promise.resolve(0);
  return new Promise((resolve) => {
    execFile("defaults", ["read", ...GLOBE_KEY], { windowsHide: true }, (error, stdout) => {
      const value = /^\s*(\d+)\s*$/.exec(error ? "" : stdout);
      resolve(value ? Number(value[1]) : null);
    });
  });
}

/** Sets "Press 🌐 key to" to Do Nothing, as the rep asked from Settings. */
export function setGlobeKeyToDoNothing(): Promise<void> {
  return new Promise((resolve, reject) => {
    execFile("defaults", ["write", ...GLOBE_KEY, "-int", "0"], { windowsHide: true }, (error) =>
      error ? reject(error) : resolve(),
    );
  });
}
