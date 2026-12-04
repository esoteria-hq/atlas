// Spawns and supervises atlas-helper; typed commands over native/contract.md.
import { execFile, spawn } from "node:child_process";
import { join, win32 } from "node:path";
import { app } from "electron";
import { isRecord } from "../../shared/narrow";
import { HelperClient, type HelperClientOptions } from "./client";
import { type Grants, grantsFrom } from "./commands";
import { verifyHelper } from "../verify-run";

/** Packaged apps carry the helper in Resources; in development it's the local build. */
export function helperPath(): string {
  const binary = process.platform === "win32" ? "atlas-helper.exe" : "atlas-helper";
  if (app.isPackaged) return join(process.resourcesPath, binary);
  return process.platform === "win32"
    ? join(app.getAppPath(), "native", "windows", "bin", "publish", binary)
    : join(app.getAppPath(), "native", "mac", ".build", "debug", binary);
}

/** Where the packaged Windows helper unpacks itself at its first start (AtlasHelper.csproj): a
 * folder in the app's own resources, which an update or uninstall replaces. .NET's default,
 * %TEMP%\.net, kept each build's 155 MB copy after the app was gone. Per-user installs only
 * (package-desktop.mjs, perMachine: false): Program Files wouldn't be writable. */
export function helperUnpacksTo(
  platform: NodeJS.Platform,
  packaged: boolean,
  resources: string,
): Record<string, string> {
  return platform === "win32" && packaged
    ? { DOTNET_BUNDLE_EXTRACT_BASE_DIR: win32.join(resources, "helper") }
    : {};
}

/** The helper Atlas keeps running (keys, typing, capture): a verify run's stand-in when its harness
 * names one (verify-run.ts `verifyHelper`), else the real one. */
export function runningHelperPath(): string {
  return verifyHelper() ?? helperPath();
}

export function startHelper(
  ports: Pick<HelperClientOptions, "onKeyEvent" | "onFocusEvent" | "onInterrupted">,
): HelperClient {
  const client = new HelperClient({
    // The Windows helper is a console program: unhidden, it opens a console window, which
    // Narrator then moves focus into.
    spawn: () =>
      spawn(runningHelperPath(), [], { stdio: ["pipe", "pipe", "inherit"], windowsHide: true }),
    ...ports,
  });
  client.start();
  return client;
}

/** A Mac's grants as macOS has them this moment, read by a helper started for it
 * (`atlas-helper permissions-now`): the running helper keeps the answers it read first, so a
 * switch turned on since would still read off there. Null when it can't be read. */
export function grantsNow(automationOf: readonly string[] = []): Promise<Grants | null> {
  return new Promise((resolve) => {
    execFile(
      helperPath(),
      ["permissions-now", ...automationOf],
      { timeout: 5_000, maxBuffer: 64 * 1024, windowsHide: true },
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
