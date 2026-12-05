// The system's bubblewrap, which a coding job's box on Linux is (`linux-box.ts`): found and
// test-started before a job runs, or the job refused, never run unboxed
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). Never one of Atlas's
// own: Ubuntu 24.04 and later let only programs with an AppArmor profile make the user namespace
// a box needs, and the distribution's /usr/bin/bwrap has one.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path/posix";

export type Bubblewrap = { bwrap: string } | { refused: string };

export interface BubblewrapPorts {
  exists(file: string): boolean;
  /** The PATH the app has. */
  path: string | undefined;
  /** Starts a box with `bwrap` as a job's is made, running nothing in it: null when it started,
   * else what it said. */
  start(bwrap: string): string | null;
  /** /etc/os-release, or null without one. */
  osRelease(): string | null;
}

/** Where every distribution's package installs it. */
const SYSTEMS = "/usr/bin/bwrap";
/** How each family of Linux installs it, by the os-release ID or ID_LIKE that names the family. */
const INSTALL: [string[], string][] = [
  [["debian", "ubuntu"], "sudo apt install bubblewrap"],
  [["fedora", "rhel", "centos"], "sudo dnf install bubblewrap"],
  [["arch"], "sudo pacman -S bubblewrap"],
  [["suse", "opensuse"], "sudo zypper install bubblewrap"],
];
/** A box as a job's is made, around nothing. */
const TRIAL = [
  "--ro-bind",
  "/",
  "/",
  "--dev",
  "/dev",
  "--proc",
  "/proc",
  "--unshare-pid",
  "--unshare-ipc",
  "--new-session",
  "--die-with-parent",
  "--cap-drop",
  "ALL",
  "--",
  "/bin/true",
];

/** Whether a job's box can be made now: once it started, it is trusted; a refusal is looked at
 * again at the next job, so one installed meanwhile is found. */
export function bubblewrap(ports: BubblewrapPorts): () => Bubblewrap {
  let found: string | null = null;
  return () => {
    if (found) return { bwrap: found };
    const bwrap = [
      SYSTEMS,
      ...(ports.path ?? "")
        .split(":")
        .filter(Boolean)
        .map((folder) => join(folder, "bwrap")),
    ].find((file) => ports.exists(file));
    if (!bwrap) return { refused: missing(ports.osRelease()) };
    const said = ports.start(bwrap);
    if (said !== null) {
      return {
        refused: `This computer has bubblewrap, but the system wouldn't let it make the box a coding job runs in (${said.trim()}), so the job didn't start.`,
      };
    }
    found = bwrap;
    return { bwrap };
  };
}

function missing(osRelease: string | null): string {
  const family = new Set(
    ["ID", "ID_LIKE"].flatMap((key) =>
      (new RegExp(`^${key}=(.*)$`, "m").exec(osRelease ?? "")?.[1] ?? "")
        .replace(/"/g, "")
        .split(/\s+/),
    ),
  );
  const command = INSTALL.find(([names]) => names.some((name) => family.has(name)))?.[1];
  const how = command
    ? `Install it with \`${command}\``
    : "Install bubblewrap with your package manager";
  return `Coding jobs on Linux run inside bubblewrap, which isn't installed on this computer, so the job didn't start. ${how}, then try again.`;
}

/** This computer's. */
export const realBubblewrap: BubblewrapPorts = {
  exists: existsSync,
  path: process.env.PATH,
  start: (bwrap) => {
    const ran = spawnSync(bwrap, TRIAL, { encoding: "utf8", timeout: 10_000, windowsHide: true });
    if (ran.status === 0) return null;
    return ran.stderr?.trim() || ran.error?.message || `it ended with ${ran.status ?? ran.signal}`;
  },
  osRelease: () => {
    try {
      return readFileSync("/etc/os-release", "utf8");
    } catch {
      return null;
    }
  },
};
