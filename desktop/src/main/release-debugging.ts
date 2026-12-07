// A user's Atlas lets no other program debug it. Chromium opens a debugging port or pipe for
// --remote-debugging-port or --remote-debugging-pipe whatever the fuses and devTools say, and
// whoever holds it runs code in Atlas's page, with its microphone and window.atlas. Node's
// --inspect needs no check here: a release's fuses turn it off.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { app } from "electron";
import { isRecord, readJson } from "../shared/narrow";

const DEBUGGING = ["remote-debugging-port", "remote-debugging-pipe"];

/** Quits a release asked to open a debugging port or pipe, before it is ready, so neither opens;
 * true when it did. A smoke build, which verify-atlas drives through its port, and development
 * start as asked. */
export function refuseDebugging(): boolean {
  if (!isRelease() || !DEBUGGING.some((name) => app.commandLine.hasSwitch(name))) return false;
  console.error("[main] A release of Atlas doesn't start with a debugging port or pipe.");
  app.exit(1);
  return true;
}

/** A packaged Atlas is a release unless its stamp says it is a smoke build. */
function isRelease(): boolean {
  if (!app.isPackaged) return false;
  try {
    const stamp = readJson(readFileSync(join(process.resourcesPath, "atlas-release.json"), "utf8"));
    return !(isRecord(stamp) && stamp["release"] === false);
  } catch {
    return true;
  }
}
