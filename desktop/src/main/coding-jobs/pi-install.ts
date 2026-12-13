// Managed Pi coding agent (`@mariozechner/pi-coding-agent`, MIT) at the version pinned in
// cloud_computer/pi/package-lock.json, installed on first use into Atlas's app data folder when
// the user doesn't already have `pi` on their PATH.
import { existsSync, mkdirSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import pkg from "../../../../cloud_computer/pi/package.json";
import lockfile from "../../../../cloud_computer/pi/package-lock.json";
import { isRecord } from "../../shared/narrow";

export interface PiInstallPorts {
  folder: string;
  /** Runs `npm ci --omit=dev --no-audit --no-fund --loglevel=error` in `into`. */
  install(into: string): Promise<void>;
}

/** The `@mariozechner/pi-coding-agent` version pinned in `cloud_computer/pi/package-lock.json`. */
export function pinnedPiVersion(): string {
  const packages: Record<string, unknown> = lockfile.packages;
  const found = packages["node_modules/@mariozechner/pi-coding-agent"];
  const version = isRecord(found) ? found["version"] : undefined;
  if (typeof version !== "string" || !version) {
    throw new Error("Atlas's Pi lockfile has no pinned version for @mariozechner/pi-coding-agent.");
  }
  return version;
}

function piBinaryPath(folder: string, version = pinnedPiVersion()): string {
  return join(folder, `pi-${version}`, "node_modules", ".bin", "pi");
}

/** Synchronous check for the managed pinned Pi binary in `folder`; null if not installed yet. */
export function installedPiBinary(folder: string): string | null {
  const binary = piBinaryPath(folder);
  return existsSync(binary) ? binary : null;
}

const installing = new Map<string, Promise<string>>();

/** The pinned Pi binary, installed into `ports.folder` when missing; single-flight per target
 * path. Removes older `pi-*` installs once the pinned version is in place. */
export function installedPi(ports: PiInstallPorts): Promise<string> {
  const version = pinnedPiVersion();
  const binary = piBinaryPath(ports.folder, version);
  if (existsSync(binary)) {
    removeOtherVersions(ports.folder, version);
    return Promise.resolve(binary);
  }
  const going = installing.get(binary) ?? install(ports, version, binary);
  installing.set(binary, going);
  return going
    .then((installed) => {
      removeOtherVersions(ports.folder, version);
      return installed;
    })
    .finally(() => installing.delete(binary));
}

function removeOtherVersions(folder: string, version: string): void {
  if (!existsSync(folder)) return;
  const kept = `pi-${version}`;
  for (const name of readdirSync(folder)) {
    if (name.startsWith("pi-") && name !== kept) {
      rmSync(join(folder, name), { recursive: true, force: true });
    }
  }
}

async function install(ports: PiInstallPorts, version: string, binary: string): Promise<string> {
  mkdirSync(ports.folder, { recursive: true, mode: 0o700 });
  const target = join(ports.folder, `pi-${version}`);
  const staging = join(ports.folder, `pi-${version}.partial`);
  rmSync(staging, { recursive: true, force: true });
  mkdirSync(staging, { recursive: true, mode: 0o700 });
  writeFileSync(join(staging, "package.json"), `${JSON.stringify(pkg, null, 2)}\n`);
  writeFileSync(join(staging, "package-lock.json"), `${JSON.stringify(lockfile, null, 2)}\n`);
  try {
    await ports.install(staging);
    if (!existsSync(join(staging, "node_modules", ".bin", "pi"))) {
      throw new Error(`Installing Pi ${version} didn't produce node_modules/.bin/pi.`);
    }
    rmSync(target, { recursive: true, force: true });
    renameSync(staging, target);
  } finally {
    rmSync(staging, { recursive: true, force: true });
  }
  return binary;
}
