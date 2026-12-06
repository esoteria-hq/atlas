// The system's bubblewrap, which a coding job's box on Linux is (`linux-box.ts`): found and
// test-started before a job runs, or the job refused, never run unboxed
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). Never one of Atlas's
// own: Ubuntu 24.04 and later let only programs with an AppArmor profile make the user namespace
// a box needs, and the distribution's /usr/bin/bwrap has one. Never one on the PATH either, where
// a program the user installed, or a job left, could stand in for it.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";

export type Bubblewrap = { bwrap: string } | { refused: string };

export interface BubblewrapPorts {
  exists(file: string): boolean;
  /** Starts a box with `bwrap` as a job's is made, running nothing in it: null when it started,
   * else what it said. */
  start(bwrap: string): string | null;
  /** /etc/os-release, or null without one. */
  osRelease(): string | null;
}

/** Where the distributions' packages install it. */
const SYSTEMS = ["/usr/bin/bwrap", "/bin/bwrap"];
/** How each family of Linux installs it, by the os-release ID or ID_LIKE that names the family. */
const INSTALL: [string[], string][] = [
  [["debian", "ubuntu"], "sudo apt install bubblewrap"],
  [["fedora", "rhel", "centos"], "sudo dnf install bubblewrap"],
  [["arch"], "sudo pacman -S bubblewrap"],
  [["suse", "opensuse"], "sudo zypper install bubblewrap"],
];
/** bubblewrap's arguments for a box with `mounts` over the system, which it shows read-only, before
 * the program the box runs: the box's own devices and processes, in a pid namespace, IPC and
 * session of its own that ends with its parent, with no capability. A job's box is made so
 * (`linux-box.ts`), and so is the trial box that tells whether one can be made. */
export function boxArgs(mounts: readonly string[]): string[] {
  return [
    "--ro-bind",
    "/",
    "/",
    "--dev",
    "/dev",
    "--proc",
    "/proc",
    ...mounts,
    "--unshare-pid",
    "--unshare-ipc",
    "--new-session",
    "--die-with-parent",
    "--cap-drop",
    "ALL",
    "--",
  ];
}

/** Whether a job's box can be made now: once it started, it is trusted; a refusal is looked at
 * again at the next job, so one installed meanwhile is found. */
export function bubblewrap(ports: BubblewrapPorts): () => Bubblewrap {
  let found: string | null = null;
  return () => {
    if (found) return { bwrap: found };
    const bwrap = SYSTEMS.find((file) => ports.exists(file));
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
  return `Coding jobs on Linux run inside the system's bubblewrap, which isn't in /usr/bin or /bin on this computer, so the job didn't start. ${how}, then try again.`;
}

export const realBubblewrap: BubblewrapPorts = {
  exists: existsSync,
  start: (bwrap) => {
    const ran = spawnSync(bwrap, [...boxArgs([]), "/bin/true"], {
      encoding: "utf8",
      timeout: 10_000,
      windowsHide: true,
    });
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
