// Strict workspace boundary path resolution (following symlinks) and oversized output spilling for
// Atlas Code workspace tools.
import { randomBytes } from "node:crypto";
import {
  existsSync,
  lstatSync,
  mkdirSync,
  readlinkSync,
  realpathSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { basename, dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { DeviceRefused } from "../device/asks";

export const OUTPUTS_DIR = ".atlas-code/outputs";
export const DEFAULT_MAX_INLINE_CHARS = 30_000;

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

function resolveRealPathWithAncestors(candidate: string, mustExist: boolean): string {
  try {
    return realpathSync(candidate);
  } catch {
    // Either candidate does not exist or it is a dangling symlink.
  }

  // If candidate itself is a dangling symlink, resolve its link target so escapes are still caught.
  try {
    const linkStat = lstatSync(candidate);
    if (linkStat.isSymbolicLink()) {
      const linkTarget = readlinkSync(candidate);
      const resolvedTarget = isAbsolute(linkTarget)
        ? resolve(linkTarget)
        : resolve(dirname(candidate), linkTarget);
      return resolveRealPathWithAncestors(resolvedTarget, mustExist);
    }
  } catch {
    // Not a symlink; fall through to ancestor walk.
  }

  if (mustExist) {
    throw new DeviceRefused("not_found", `Path does not exist: ${candidate}`);
  }

  const tail: string[] = [];
  let cursor = candidate;
  while (true) {
    if (existsSync(cursor)) {
      const realAncestor = realpathSync(cursor);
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
