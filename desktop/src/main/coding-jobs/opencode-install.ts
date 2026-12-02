// Atlas's coding agent on this Mac: OpenCode (MIT) at the version the cloud computer's lockfile
// pins (cloud_computer/coding_agent/package-lock.json, the same file), installed on first use into
// Atlas's own app data folder. Only this Mac's platform package is fetched, from the address the
// lockfile names, and checked against its sha512 before anything is unpacked; no npm is needed
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md). A desktop release that moves
// the pin brings the new version on the first job after it, which deletes the older downloads.
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import lockfile from "../../../../cloud_computer/coding_agent/package-lock.json";
import { isRecord } from "../../shared/narrow";

export interface InstallPorts {
  /** Atlas's own folder for it, in its app data. */
  folder: string;
  /** This Mac's processor, as Node names it: arm64 or x64. */
  arch: string;
  fetch(url: string): Promise<Uint8Array>;
  /** Unpacks a .tgz into a folder. */
  untar(archive: string, into: string): Promise<void>;
}

interface Locked {
  version?: string;
  resolved?: string;
  integrity?: string;
}

/** The package the lockfile pins for this Mac's processor. */
export function pinned(arch: string): Required<Locked> {
  const packages: Record<string, unknown> = lockfile.packages;
  const found = packages[`node_modules/@opencode/cli-darwin-${arch}`];
  const locked: Locked | undefined = isRecord(found) ? found : undefined;
  if (!locked?.version || !locked.resolved || !locked.integrity) {
    throw new Error(`Atlas's coding agent has no build for this Mac's processor (${arch}).`);
  }
  return { version: locked.version, resolved: locked.resolved, integrity: locked.integrity };
}

const installing = new Map<string, Promise<string>>();

/** The pinned OpenCode's program, installed first when it isn't yet; one install at a time. Once
 * it is in place, every other version's download in the folder is deleted. */
export function installedOpenCode(ports: InstallPorts): Promise<string> {
  const { version } = pinned(ports.arch);
  const binary = join(ports.folder, `opencode-${version}`, "package", "bin", "opencode");
  if (existsSync(binary)) {
    removeOtherVersions(ports.folder, version);
    return Promise.resolve(binary);
  }
  const going = installing.get(binary) ?? install(ports, binary);
  installing.set(binary, going);
  return going
    .then((installed) => {
      removeOtherVersions(ports.folder, version);
      return installed;
    })
    .finally(() => installing.delete(binary));
}

/** Only the pinned version ever runs again: the app's own pin moves only with a desktop release. A
 * job still running an older one keeps it, as an unlinked program runs on. */
function removeOtherVersions(folder: string, version: string): void {
  const kept = `opencode-${version}`;
  for (const name of readdirSync(folder)) {
    if (name.startsWith("opencode-") && name !== kept) {
      rmSync(join(folder, name), { recursive: true, force: true });
    }
  }
}

async function install(ports: InstallPorts, binary: string): Promise<string> {
  const { version, resolved, integrity } = pinned(ports.arch);
  const bytes = await ports.fetch(resolved);
  const sum = `sha512-${createHash("sha512").update(bytes).digest("base64")}`;
  if (sum !== integrity) {
    throw new Error(`The download of Atlas's coding agent ${version} didn't match its checksum.`);
  }
  mkdirSync(ports.folder, { recursive: true, mode: 0o700 });
  const archive = join(ports.folder, `opencode-${version}.tgz`);
  const unpacking = join(ports.folder, `opencode-${version}.partial`);
  rmSync(unpacking, { recursive: true, force: true });
  mkdirSync(unpacking);
  writeFileSync(archive, bytes);
  try {
    await ports.untar(archive, unpacking);
    renameSync(unpacking, join(ports.folder, `opencode-${version}`));
  } finally {
    rmSync(archive, { force: true });
    rmSync(unpacking, { recursive: true, force: true });
  }
  return binary;
}
