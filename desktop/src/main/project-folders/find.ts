// The user's Project folders on this computer (`coding.projects`, under Commands): the git projects
// in the home folder, found by a walk nearest-first that skips hidden folders, the system's own
// (~/Library, ~/snap), off-limits places, dependency folders, macOS packages and links, and stops
// at a project's .git, at its depth, its count and its time. Each project's HEAD and config are
// read as text, never by running git: a project's config can name programs git would run.
import { constants, type Dirent } from "node:fs";
import { open, readdir, realpath } from "node:fs/promises";
import { basename, join, relative, resolve } from "node:path";
import type {
  CodingProjectsResult,
  GuardedFolder,
  ProjectFolder,
  ProjectOrigin,
} from "../../contract/generated";
import { withoutSignIns } from "../coding-jobs/push";
import type { DeviceHandlers } from "../device/asks";

/** How far the walk goes: a project five folders under the home folder at most (ghq's
 * `~/ghq/github.com/owner/name` is four), 200 projects (the contract's bound), five seconds (a
 * question in chat waits on it; the engine waits 30). */
const MOST_DEPTH = 5;
const MOST_PROJECT_FOLDERS = 200;
const MOST_MS = 5_000;
/** The contract's bounds, which a project past them would break for the whole answer. */
const LONGEST_NAME = 255;
const LONGEST_PATH = 1024;
const LONGEST_BRANCH = 255;
const LONGEST_REPO = 201;
const LONGEST_ADDRESS = 1024;
/** git's own files are small; a bigger one is read only this far. */
const MOST_GIT_FILE_BYTES = 64 * 1024;
/** Folders that hold what a project depends on or builds, never the user's own projects. */
const DEPENDENCIES = new Set([
  "node_modules",
  "venv",
  "vendor",
  "target",
  "dist",
  "build",
  "__pycache__",
]);
/** macOS packages: an app's or a media library's insides are never a project, and Photos' library
 * is a place macOS guards. A Mac's alone: elsewhere a folder so named is the user's own. */
const PACKAGE = /\.(?:app|photoslibrary|musiclibrary)$/i;
/** The home folder's own folders that hold the system's, never the user's projects: macOS's
 * Library; on Linux, snap's apps' data (Flatpak's, Wine's and Steam's are hidden, so skipped
 * already). */
const SYSTEMS: Partial<Record<NodeJS.Platform, ReadonlySet<string>>> = {
  darwin: new Set(["Library"]),
  linux: new Set(["snap"]),
};
/** The folders of the home folder macOS keeps Atlas out of until the user lets it in. */
const GUARDED = new Map<string, GuardedFolder>([
  ["Desktop", "desktop"],
  ["Documents", "documents"],
  ["Downloads", "downloads"],
]);
/** A GitHub address, https or ssh, with or without a user, a port or `.git`: its owner and name. */
const GITHUB =
  /^(?:(?:https?|git|ssh|git\+ssh):\/\/(?:[^@/]+@)?(?:www\.|ssh\.)?github\.com(?::\d+)?\/|(?:[^@/:]+@)?github\.com:\/?)([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?\/?$/i;

export interface ProjectFolderPorts {
  /** The user's home folder, where it really is: `~` in every path sent. */
  home: string;
  /** The computer's system, which keeps folders of its own in the home folder. */
  platform: NodeJS.Platform;
  /** Whether a real path is off-limits (`offLimitsOn`), Atlas's own folders among them. */
  offLimits(real: string): boolean;
  /** Whether macOS lets Atlas into one of the folders it guards, never bringing up its prompt. */
  access(folder: GuardedFolder): Promise<"allowed" | "needs_permission">;
  /** Milliseconds, for the time limit. */
  now(): number;
}

export function projectFolders(ports: ProjectFolderPorts): Pick<DeviceHandlers, "coding.projects"> {
  return { "coding.projects": () => findProjectFolders(ports) };
}

/** The project folders in the home folder, nearest first and by name within a folder; `cut` when
 * the walk stopped at its count or time before it had looked everywhere. */
export async function findProjectFolders(ports: ProjectFolderPorts): Promise<CodingProjectsResult> {
  const started = ports.now();
  const folders: ProjectFolder[] = [];
  const notAllowed: GuardedFolder[] = [];
  const ended = (cut: boolean) => ({ folders, cut, not_allowed: notAllowed });
  const systems = SYSTEMS[ports.platform];
  const mac = ports.platform === "darwin";
  let level = [ports.home];
  for (let depth = 0; level.length > 0; depth += 1) {
    const next: string[] = [];
    for (const folder of level) {
      if (ports.now() - started >= MOST_MS) return ended(true);
      const entries = await entriesOf(folder);
      const git = entries.find((entry) => entry.name === ".git");
      // A home folder kept in git (the user's dotfiles) is no project: the walk goes on inside it.
      if (git && depth > 0) {
        const found = await projectAt(folder, git, ports);
        if (found) folders.push(found);
        if (folders.length === MOST_PROJECT_FOLDERS) return ended(true);
        continue;
      }
      if (depth === MOST_DEPTH) continue;
      for (const entry of entries) {
        if (!entry.isDirectory() || isSkipped(entry.name) || (mac && PACKAGE.test(entry.name))) {
          continue;
        }
        const path = join(folder, entry.name);
        if ((depth === 0 && systems?.has(entry.name)) || ports.offLimits(path)) continue;
        const guarded = depth === 0 ? GUARDED.get(entry.name) : undefined;
        if (guarded && (await ports.access(guarded)) === "needs_permission") {
          notAllowed.push(guarded);
          continue;
        }
        next.push(path);
      }
    }
    level = next;
  }
  return ended(false);
}

function isSkipped(name: string): boolean {
  return name.startsWith(".") || DEPENDENCIES.has(name);
}

/** A folder's entries by name; none when it can't be read. */
async function entriesOf(folder: string): Promise<Dirent[]> {
  try {
    const entries = await readdir(folder, { withFileTypes: true });
    return entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  } catch {
    return [];
  }
}

/** The project at `folder`, whose `.git` is git's folder, or a file naming it (a linked worktree);
 * null when git's folder isn't found or is off-limits, or the project is past the contract's
 * bounds. */
async function projectAt(
  folder: string,
  git: Dirent,
  ports: ProjectFolderPorts,
): Promise<ProjectFolder | null> {
  const name = basename(folder);
  const path = `~/${relative(ports.home, folder)}`;
  if (name.length > LONGEST_NAME || path.length > LONGEST_PATH) return null;
  const gitFolder = git.isDirectory()
    ? join(folder, ".git")
    : git.isFile()
      ? await named(folder, gitDirOf(await textOf(join(folder, ".git"))), ports)
      : null;
  if (gitFolder === null) return null;
  // A linked worktree's own folder names the project's, where its config is.
  const common = await textOf(join(gitFolder, "commondir"));
  const shared = common === null ? gitFolder : await named(gitFolder, common.trim(), ports);
  if (shared === null) return null;
  const found = shownFrom(ports.home, originOf(await textOf(join(shared, "config"))));
  // An address past the contract's bound would refuse the whole answer: the project goes without it.
  const origin: ProjectOrigin =
    found.kind === "other" && found.address.length > LONGEST_ADDRESS ? { kind: "none" } : found;
  return { name, path, branch: branchOf(await textOf(join(gitFolder, "HEAD"))), origin };
}

/** An origin in a folder of the home folder as the user reads it, `~/…`. */
function shownFrom(home: string, origin: ProjectOrigin): ProjectOrigin {
  if (origin.kind !== "other" || !origin.address.startsWith(`${home}/`)) return origin;
  return { kind: "other", address: `~/${origin.address.slice(home.length + 1)}` };
}

/** Where `to` (from `from`) really is, unless it isn't there or is off-limits. */
async function named(
  from: string,
  to: string | null,
  ports: ProjectFolderPorts,
): Promise<string | null> {
  if (!to) return null;
  try {
    const real = await realpath(resolve(from, to));
    return ports.offLimits(real) ? null : real;
  } catch {
    return null;
  }
}

function gitDirOf(gitFile: string | null): string | null {
  return /^gitdir:\s*(.+?)\s*$/m.exec(gitFile ?? "")?.[1] ?? null;
}

/** A file of git's as text, never through a link and never anything but a plain file (a pipe
 * would hold the walk); null when it can't be read. */
async function textOf(path: string): Promise<string | null> {
  try {
    const file = await open(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
    try {
      if (!(await file.stat()).isFile()) return null;
      const bytes = Buffer.alloc(MOST_GIT_FILE_BYTES);
      const { bytesRead } = await file.read(bytes, 0, MOST_GIT_FILE_BYTES, 0);
      return bytes.subarray(0, bytesRead).toString("utf8");
    } finally {
      await file.close();
    }
  } catch {
    return null;
  }
}

/** The branch HEAD names; null for a HEAD on a commit, or one that can't be read. */
function branchOf(head: string | null): string | null {
  const branch = /^ref:\s*refs\/heads\/(\S+)\s*$/m.exec(head ?? "")?.[1];
  return branch && branch.length <= LONGEST_BRANCH ? branch : null;
}

/** Where `origin` is, from git's config: its first `url`, as GitHub's owner/name when it is a
 * GitHub address; none when it is empty, as git pushes nowhere then. Sections and keys are named
 * without case; a value may be quoted and followed by a comment. */
function originOf(config: string | null): ProjectOrigin {
  let inOrigin = false;
  for (const line of (config ?? "").split(/\r?\n/)) {
    const section = /^\s*\[\s*([A-Za-z0-9.-]+)(?:\s+"([^"]*)")?\s*\]/.exec(line);
    if (section) {
      const kind = section[1]?.toLowerCase();
      inOrigin = (kind === "remote" && section[2] === "origin") || kind === "remote.origin";
      continue;
    }
    const url = inOrigin ? /^\s*url\s*=\s*(?:"([^"]*)"|([^\s#;]*))/i.exec(line) : null;
    if (url) return remoteOf(url[1] ?? url[2] ?? "");
  }
  return { kind: "none" };
}

/** Where a remote's address is: GitHub's owner/name when it is a GitHub address (https or ssh),
 * else the address without the sign-in it may carry. */
export function remoteOf(url: string): ProjectOrigin {
  const address = url.trim();
  if (!address) return { kind: "none" };
  const elsewhere: ProjectOrigin = { kind: "other", address: withoutSignIns(address) };
  const [, owner, name] = GITHUB.exec(address) ?? [];
  if (!owner || !name || [owner, name].some((part) => part === "." || part === "..")) {
    return elsewhere;
  }
  const repo = `${owner}/${name}`;
  return repo.length <= LONGEST_REPO ? { kind: "github", repo } : elsewhere;
}
