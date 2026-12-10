// Spawns and supervises atlas-helper; typed commands over native/contract.md.
import { execFile, spawn } from "node:child_process";
import { join } from "node:path";
import { app, screen } from "electron";
import { isRecord } from "../../shared/narrow";
import { HelperClient, type HelperClientOptions } from "./client";
import { type Grants, grantsFrom, type PixelPoints } from "./commands";
import { verifyHelper } from "../verify-run";
import { helperEnvironment } from "./unpacking";

export function helperPath(): string {
  const binary = process.platform === "win32" ? "atlas-helper.exe" : "atlas-helper";
  if (app.isPackaged) return join(process.resourcesPath, binary);
  return process.platform === "win32"
    ? join(app.getAppPath(), "native", "windows", "bin", "publish", binary)
    : join(app.getAppPath(), "native", "mac", ".build", "debug", binary);
}

/** Windows' helper speaks physical pixels; a Mac's speaks Electron's points already. */
export function windowsPoints(): PixelPoints | null {
  if (process.platform !== "win32") return null;
  return {
    point: (point) => screen.screenToDipPoint(point),
    rect: (rect) => screen.screenToDipRect(null, rect),
  };
}

/** The helper Atlas keeps running (keys, typing, capture): a verify run's stand-in when its harness
 * names one (verify-run.ts `verifyHelper`), else the real one. */
export function runningHelperPath(): string {
  return verifyHelper() ?? helperPath();
}

export function startHelper(
  ports: Pick<
    HelperClientOptions,
    "onKeyEvent" | "onFocusEvent" | "onScreenInputEvent" | "onInterrupted"
  >,
): HelperClient {
  const client = new HelperClient({
    // Linux ships no native atlas-helper; skip spawning unless a verify stand-in is configured.
    unavailable: process.platform === "linux" && !verifyHelper(),
    // The Windows helper is a console program: unhidden, it opens a console window Narrator
    // focuses.
    spawn: () =>
      spawn(runningHelperPath(), [], {
        stdio: ["pipe", "pipe", "inherit"],
        windowsHide: true,
        env: helperEnvironment(),
      }),
    ...ports,
  });
  client.start();
  return client;
}

/** A Mac's grants as macOS has them now, read by a fresh helper (a running one keeps the answers
 * it read first); null when they can't be read. */
export function grantsNow(automationOf: readonly string[] = []): Promise<Grants | null> {
  return new Promise((resolve) => {
    execFile(
      helperPath(),
      ["permissions-now", ...automationOf],
      { timeout: 5_000, maxBuffer: 64 * 1024, windowsHide: true, env: helperEnvironment() },
      (error, stdout) => {
        if (error) return resolve(null);
        try {
          const reply: unknown = JSON.parse(stdout);
          resolve(isRecord(reply) && reply["ok"] === true ? grantsFrom(reply) : null);
        } catch {
          resolve(null);
        }
      },
    );
  });
}

export { type GrantName, type Grants, type HelperAccess, Helper } from "./commands";
