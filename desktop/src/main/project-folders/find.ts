// The user's Project folders on this Mac (`coding.projects`): the git projects in the home folder.
// HEAD and config are read as text, never by running git: a config can name programs git would run.
import { constants, type Dirent } from "node:fs";
import { open, readdir, realpath } from "node:fs/promises";
import { basename, join, relative, resolve } from "node:path";
import type {
  CodingProjectsResult,
  GuardedFolder,
  ProjectFolder,
  ProjectOrigin,
} from "../../contract/generated";
import type { DeviceHandlers } from "../device/asks";

const MOST_DEPTH = 5;
const MOST_PROJECT_FOLDERS = 200;
const MOST_MS = 5_000;
const LONGEST_NAME = 255;
const LONGEST_PATH = 1024;
const LONGEST_BRANCH = 255;
const LONGEST_REPO = 201;
const MOST_GIT_FILE_BYTES = 64 * 1024;
const DEPENDENCIES = new Set([
  "node_modules",
  "venv",
  "vendor",
  "target",
  "dist",
  "build",
  "__pycache__",
]);
// An app's or a media library's insides are never a project, and macOS guards Photos' library.
const PACKAGE = /\.(?:app|photoslibrary|musiclibrary)$/i;
/** The folders of the home folder macOS keeps Atlas out of until the user lets it in. */
const GUARDED = new Map<string, GuardedFolder>([
  ["Desktop", "desktop"],
  ["Documents", "documents"],
  ["Downloads", "downloads"],
]);
const GITHUB =
  /^(?:(?:https?|git|ssh|git\+ssh):\/\/(?:[^@/]+@)?(?:www\.|ssh\.)?github\.com(?::\d+)?\/|(?:[^@/:]+@)?github\.com:\/?)([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?\/?$/i;

export interface ProjectFolderPorts {
  /** The user's home folder, where it really is; paths sent name it `~`. */
  home: string;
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
  let level = [ports.home];
  for (let depth = 0; level.length > 0; depth += 1) {
    const next: string[] = [];
    for (const folder of level) {
      if (ports.now() - started >= MOST_MS) return ended(true);
      const entries = await entriesOf(folder);
      const git = entries.find((entry) => entry.name === ".git");
      if (git && folder !== ports.home) {
        const found = await projectAt(folder, git, ports);
        if (found) folders.push(found);
        if (folders.length === MOST_PROJECT_FOLDERS) return ended(true);
        continue;
      }
      if (depth === MOST_DEPTH) continue;
      for (const entry of entries) {
        if (!entry.isDirectory() || isSkipped(entry.name)) continue;
        const path = join(folder, entry.name);
        if ((depth === 0 && entry.name === "Library") || ports.offLimits(path)) continue;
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
  return name.startsWith(".") || DEPENDENCIES.has(name) || PACKAGE.test(name);
}

async function entriesOf(folder: string): Promise<Dirent[]> {
  try {
    const entries = await readdir(folder, { withFileTypes: true });
    return entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  } catch {
    return [];
  }
}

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
  return {
    name,
    path,
    branch: branchOf(await textOf(join(gitFolder, "HEAD"))),
    origin: originOf(await textOf(join(shared, "config"))),
  };
}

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

// Never through a link, and only a plain file: a pipe would hold the walk.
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

function branchOf(head: string | null): string | null {
  const branch = /^ref:\s*refs\/heads\/(\S+)\s*$/m.exec(head ?? "")?.[1];
  return branch && branch.length <= LONGEST_BRANCH ? branch : null;
}

// git's config names sections and keys without case; a value may be quoted and followed by a
// comment.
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

export function remoteOf(url: string): ProjectOrigin {
  const [, owner, name] = GITHUB.exec(url.trim()) ?? [];
  if (!owner || !name || [owner, name].some((part) => part === "." || part === "..")) {
    return { kind: "other" };
  }
  const repo = `${owner}/${name}`;
  return repo.length <= LONGEST_REPO ? { kind: "github", repo } : { kind: "other" };
}
