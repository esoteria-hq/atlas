// Running Apple's osascript for the apps Atlas drives on a Mac (Notes, Messages): the runner, and a
// script's failure read back as the app's refusal. -1743 is macOS refusing Atlas control of the
// app (Automation); anything else is the app's own error, in its words.
import { execFile } from "node:child_process";
import { DeviceRefused } from "./device/asks";

export type ScriptRun = (
  args: string[],
) => Promise<{ code: number; stdout: string; stderr: string }>;

/** Where the rep allows Atlas to control another app. */
export const AUTOMATION_SETTINGS =
  "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation";

/** An app can take a while over a big library; past this the ask fails rather than hangs. */
const SCRIPT_MS = 25_000;

/** osascript itself, given its arguments. */
export const osascript: ScriptRun = (args) =>
  new Promise((resolve) => {
    execFile(
      "/usr/bin/osascript",
      args,
      { timeout: SCRIPT_MS, maxBuffer: 64 * 1024 * 1024, windowsHide: true },
      (error, stdout, stderr) => {
        const code = error ? (typeof error.code === "number" ? error.code : 1) : 0;
        resolve({ code, stdout, stderr: stderr || (error?.message ?? "") });
      },
    );
  });

/** A failed script's stderr as the refusal of `app` (Notes, Messages), in the rep's words. */
export function scriptRefusal(stderr: string, app: string, failed: string): DeviceRefused {
  const number = /\((-?\d+)\)\s*$/.exec(stderr.trim())?.[1];
  if (number === "-1743") {
    return new DeviceRefused(
      "no_permission",
      `Atlas isn't allowed to control ${app} on this Mac. Allow it in System Settings,` +
        " Privacy & Security, Automation, under Atlas.",
    );
  }
  const said = stderr
    .trim()
    .replace(/^.*?execution error:\s*/s, "")
    .replace(/^(Error:\s*)+/, "");
  return new DeviceRefused("failed", `${failed}: ${said || "it gave no reason"}`);
}
