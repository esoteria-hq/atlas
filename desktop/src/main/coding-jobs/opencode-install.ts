// Atlas's coding agent on this computer: OpenCode (MIT) at the version the cloud computer's
// lockfile pins (cloud_computer/coding_agent/package-lock.json, the same file), installed on first
// use into Atlas's own app data folder. Only this computer's build is fetched, from the address the
// lockfile names, and checked against its sha512 before anything is unpacked; no npm is needed
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md). A desktop release that moves
// the pin brings the new version on the first job after it, which deletes the older downloads.
import { createHash } from "node:crypto";
import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { join } from "node:path";
import lockfile from "../../../../cloud_computer/coding_agent/package-lock.json";
import { isRecord } from "../../shared/narrow";

/** What picks this computer's build of OpenCode: its system and processor as Node names them
 * (darwin or linux, arm64 or x64), on Linux whether its C library is musl (Alpine's) rather than
 * glibc, and whether its x64 processor has AVX2, without which the plain build stops at its first
 * such instruction, so OpenCode's own installer takes the baseline build there. */
export interface Machine {
  platform: NodeJS.Platform;
  arch: string;
  musl: boolean;
  avx2: boolean;
}

export interface InstallPorts {
  /** Atlas's own folder for it, in its app data. */
  folder: string;
  machine: Machine;
  /** The server's answer, whatever its status. */
  fetch(url: string): Promise<Response>;
  /** Unpacks a .tgz into a folder. */
  untar(archive: string, into: string): Promise<void>;
}

interface Locked {
  version?: string;
  resolved?: string;
  integrity?: string;
}

/** This computer, as its build is picked. A Mac takes the plain x64 build whatever its
 * processor, as it always has. */
export function thisMachine(): Machine {
  const linux = process.platform === "linux";
  return {
    platform: process.platform,
    arch: process.arch,
    musl: linux && !runsOnGlibc(),
    avx2: !(linux && process.arch === "x64") || hasAvx2(),
  };
}

/** Node's report names the glibc it runs on, and none on musl. */
function runsOnGlibc(): boolean {
  const report: unknown = process.report.getReport();
  const header = isRecord(report) ? report["header"] : null;
  return isRecord(header) && typeof header["glibcVersionRuntime"] === "string";
}

function hasAvx2(): boolean {
  try {
    return /\bavx2\b/.test(readFileSync("/proc/cpuinfo", "utf8"));
  } catch {
    return true;
  }
}

/** The package the lockfile pins for this computer's build. */
export function pinned({ platform, arch, musl, avx2 }: Machine): Required<Locked> {
  const linux = platform === "linux";
  const baseline = linux && arch === "x64" && !avx2 ? "-baseline" : "";
  const libc = linux && musl ? "-musl" : "";
  const packages: Record<string, unknown> = lockfile.packages;
  const found = packages[`node_modules/@opencode/cli-${platform}-${arch}${baseline}${libc}`];
  const locked: Locked | undefined = isRecord(found) ? found : undefined;
  if (!locked?.version || !locked.resolved || !locked.integrity) {
    throw new Error(`Atlas's coding agent has no build for this computer (${platform} ${arch}).`);
  }
  return { version: locked.version, resolved: locked.resolved, integrity: locked.integrity };
}

const installing = new Map<string, Promise<string>>();
/** How many times the download is tried, and the pause between tries: a brief network change
 * (Wi-Fi roaming, a VPN coming up) fails a download in flight, and the registry answers with a
 * server error now and then. */
const TRIES = 3;
const PAUSE_MS = 2_000;

/** The pinned OpenCode's program, installed first when it isn't yet; one install at a time. Once
 * it is in place, every other version's download in the folder is deleted. */
export function installedOpenCode(ports: InstallPorts): Promise<string> {
  const { version } = pinned(ports.machine);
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
  const { version, resolved, integrity } = pinned(ports.machine);
  const bytes = await downloaded(ports, resolved);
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

async function downloaded(ports: InstallPorts, url: string): Promise<Uint8Array> {
  for (let tried = 1; ; tried += 1) {
    try {
      const answer = await ports.fetch(url);
      if (!answer.ok) {
        throw new Error(
          `The download of Atlas's coding agent failed: its server answered ${answer.status} ${answer.statusText}`.trim(),
        );
      }
      return new Uint8Array(await answer.arrayBuffer());
    } catch (error) {
      if (tried === TRIES) throw error;
      await new Promise((resolve) => setTimeout(resolve, PAUSE_MS));
    }
  }
}
