// Strict workspace boundary path resolution (following symlinks) and oversized output spilling for
// Atlas Code workspace tools.
import { randomBytes } from "node:crypto";
import { lstatSync, mkdirSync, readlinkSync, realpathSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { errorCode } from "../../shared/narrow";
import { DeviceRefused } from "../device/asks";

export const OUTPUTS_DIR = ".atlas-code/outputs";
export const DEFAULT_MAX_INLINE_CHARS = 30_000;
const MAX_SYMLINK_DEPTH = 40;

export interface ResolvedWorkspacePath {
  real: string;
  relative: string;
}

export interface SpilledOutput {
  text: string;
  truncated: boolean;
  spilledPath: string | null;
}

/** Validates and resolves the workspace root directory to its canonical real path. */
export function resolveWorkspaceRoot(
  workspace: string,
  offLimits?: (real: string) => boolean,
): string {
  if (!workspace || workspace.includes("\0")) {
    throw new DeviceRefused("bad_request", "Workspace path is invalid.");
  }
  let real: string;
  try {
    real = realpathSync(workspace);
  } catch {
    throw new DeviceRefused("not_found", `Workspace folder does not exist: ${workspace}`);
  }
  if (!statSync(real).isDirectory()) {
    throw new DeviceRefused("bad_request", `Workspace path is not a directory: ${workspace}`);
  }
  if (offLimits?.(real)) {
    throw new DeviceRefused("off_limits", `Workspace path is off-limits: ${workspace}`);
  }
  return real;
}

/** Resolves `targetPath` strictly inside `workspaceRoot`, following symlinks (and resolving
 * nearest existing ancestors for new files) while refusing escapes and off-limits paths. */
export function resolveWorkspacePath(
  workspaceRoot: string,
  targetPath: string,
  options?: { mustExist?: boolean; offLimits?: ((real: string) => boolean) | undefined },
): ResolvedWorkspacePath {
  if (!targetPath || targetPath.includes("\0")) {
    throw new DeviceRefused("bad_request", "Target path is invalid.");
  }
  const canonicalRoot = realpathSync(workspaceRoot);
  const candidate = isAbsolute(targetPath)
    ? resolve(targetPath)
    : resolve(canonicalRoot, targetPath);

  const real = resolveRealPathWithAncestors(candidate, options?.mustExist ?? false);

  if (!isWithinDirectory(canonicalRoot, real)) {
    throw new DeviceRefused("off_limits", `Path escapes workspace boundary: ${targetPath}`);
  }
  if (options?.offLimits?.(real)) {
    throw new DeviceRefused("off_limits", `Path is off-limits: ${targetPath}`);
  }

  const rel = relative(canonicalRoot, real).split(sep).join("/");
  return { real, relative: rel || "." };
}

function resolveRealPathWithAncestors(
  candidate: string,
  mustExist: boolean,
  visited = new Set<string>(),
  depth = 0,
): string {
  try {
    return realpathSync(candidate);
  } catch (error) {
    const code = errorCode(error);
    if (code === "ELOOP") {
      throw new DeviceRefused("bad_request", `Symlink loop while resolving path: ${candidate}`);
    }
    if (code !== "ENOENT" && code !== "ENOTDIR") {
      throw new DeviceRefused("bad_request", `Cannot resolve path: ${candidate}`);
    }
  }

  let linkTarget: string | null = null;
  try {
    if (lstatSync(candidate).isSymbolicLink()) {
      linkTarget = readlinkSync(candidate);
    }
  } catch (error) {
    const code = errorCode(error);
    if (code === "ELOOP") {
      throw new DeviceRefused("bad_request", `Symlink loop while resolving path: ${candidate}`);
    }
    if (code !== "ENOENT" && code !== "ENOTDIR") {
      throw new DeviceRefused("bad_request", `Cannot inspect path: ${candidate}`);
    }
  }

  if (linkTarget !== null) {
    if (visited.has(candidate) || depth >= MAX_SYMLINK_DEPTH) {
      throw new DeviceRefused("bad_request", `Symlink loop or depth limit exceeded: ${candidate}`);
    }
    visited.add(candidate);
    const resolvedTarget = isAbsolute(linkTarget)
      ? resolve(linkTarget)
      : resolve(dirname(candidate), linkTarget);
    return resolveRealPathWithAncestors(resolvedTarget, mustExist, visited, depth + 1);
  }

  if (mustExist) {
    throw new DeviceRefused("not_found", `Path does not exist: ${candidate}`);
  }

  const tail: string[] = [];
  let cursor = candidate;
  while (true) {
    let stat: ReturnType<typeof lstatSync> | null = null;
    try {
      stat = lstatSync(cursor);
    } catch (error) {
      const code = errorCode(error);
      if (code === "ELOOP") {
        throw new DeviceRefused("bad_request", `Symlink loop while resolving path: ${cursor}`);
      }
      if (code !== "ENOENT" && code !== "ENOTDIR") {
        throw new DeviceRefused("bad_request", `Cannot inspect path: ${cursor}`);
      }
    }
    if (stat !== null) {
      const realAncestor = stat.isSymbolicLink()
        ? resolveRealPathWithAncestors(cursor, false, visited, depth)
        : realpathSync(cursor);
      return tail.length > 0 ? join(realAncestor, ...tail.reverse()) : realAncestor;
    }
    const parent = dirname(cursor);
    if (parent === cursor) {
      throw new DeviceRefused("off_limits", `Cannot resolve path ancestor: ${candidate}`);
    }
    tail.push(basename(cursor));
    cursor = parent;
  }
}

/** True when `candidate` equals `directory` or lies inside it. */
export function isWithinDirectory(directory: string, candidate: string): boolean {
  if (candidate === directory) return true;
  const prefix = directory.endsWith(sep) ? directory : `${directory}${sep}`;
  return candidate.startsWith(prefix);
}

/** Spills `text` to `<workspace>/.atlas-code/outputs/<prefix>-<id>.txt` when longer than
 * `maxChars`, returning a bounded inline preview and the workspace-relative spilled path. */
export function spillOutput(
  workspace: string,
  prefix: string,
  text: string,
  maxChars: number = DEFAULT_MAX_INLINE_CHARS,
): SpilledOutput {
  if (text.length <= maxChars) {
    return { text, truncated: false, spilledPath: null };
  }
  const canonicalRoot = realpathSync(workspace);
  const safePrefix = prefix.replace(/[^a-zA-Z0-9_-]/g, "") || "output";
  const id = randomBytes(6).toString("hex");
  const fileName = `${safePrefix}-${id}.txt`;
  const outputsDir = join(canonicalRoot, ".atlas-code", "outputs");
  mkdirSync(outputsDir, { recursive: true });
  const fullPath = join(outputsDir, fileName);
  writeFileSync(fullPath, text, "utf8");
  const spilledPath = `${OUTPUTS_DIR}/${fileName}`;

  if (maxChars <= 0) {
    return { text: "", truncated: true, spilledPath };
  }

  const notice = `\n\n[Output truncated (${text.length} chars); full output saved to ${spilledPath}]`;
  const keep = Math.max(0, maxChars - notice.length);
  const preview = keep > 0 ? text.slice(0, keep) + notice : text.slice(0, maxChars);
  return { text: preview, truncated: true, spilledPath };
}
