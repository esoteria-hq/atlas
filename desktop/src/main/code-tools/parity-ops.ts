// Remote-parity Atlas Code workspace handlers on Electron desktop:
// `code.checkpoint_snapshot`, `code.checkpoint_restore`, `code.diff_snapshot`,
// `code.archive_segment`, `code.worktree_create`, and `code.worktree_finalize`.
// Mirrors `atlas/tools/code_checkpoints.py`, `atlas/harness/code_run.py`, and
// `atlas/tools/code_worktree_tasks.py` with workspace boundary checks and isolated temporary
// `GIT_INDEX_FILE` operations.
import { execFile } from "node:child_process";
import {
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmdirSync,
  rmSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";
import type {
  CodeArchiveSegmentParams,
  CodeArchiveSegmentResult,
  CodeCheckpointRestoreParams,
  CodeCheckpointRestoreResult,
  CodeCheckpointSnapshotParams,
  CodeCheckpointSnapshotResult,
  CodeDiffSnapshotParams,
  CodeDiffSnapshotResult,
  CodeWorktreeCreateParams,
  CodeWorktreeCreateResult,
  CodeWorktreeFinalizeParams,
  CodeWorktreeFinalizeResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { isWithinDirectory, resolveWorkspacePath, resolveWorkspaceRoot } from "./workspace";

const GIT_TIMEOUT_MS = 20_000;
const GIT_MAX_BUFFER = 16 * 1024 * 1024;
const TREE_SHA_RE = /^[0-9a-f]{40}$/;
const DEFAULT_MAX_DIFF_CHARS = 48_000;
const MAX_UNTRACKED_PREVIEW_BYTES = 12_000;
const MAX_UNTRACKED_PREVIEW_FILES = 6;
const WORKTREES_DIR_NAME = ".atlas-worktrees";
const MAX_SLUG_CHARS = 24;
const MAX_SUMMARY_FILES = 8;

type CodeParityHandlers = Pick<
  DeviceHandlers,
  | "code.checkpoint_snapshot"
  | "code.checkpoint_restore"
  | "code.diff_snapshot"
  | "code.archive_segment"
  | "code.worktree_create"
  | "code.worktree_finalize"
>;

interface ParityOpsConfig {
  env: Record<string, string | undefined>;
  offLimits?: ((real: string) => boolean) | undefined;
}

interface Ran {
  ok: boolean;
  stdout: string;
  stderr: string;
}

function buildGitEnv(
  env: Record<string, string | undefined>,
  indexFile?: string,
): Record<string, string | undefined> {
  const merged: Record<string, string | undefined> = {
    ...env,
    GIT_TERMINAL_PROMPT: "0",
    GIT_OPTIONAL_LOCKS: "0",
    LC_ALL: "C",
  };
  if (indexFile !== undefined) {
    merged["GIT_INDEX_FILE"] = indexFile;
  }
  return merged;
}

function runGit(
  cwd: string,
  args: readonly string[],
  env: Record<string, string | undefined>,
  indexFile?: string,
): Promise<Ran> {
  return new Promise((resolveDone) => {
    execFile(
      "git",
      ["-c", "core.quotePath=false", "-c", "color.ui=never", ...args],
      {
        cwd,
        env: buildGitEnv(env, indexFile),
        timeout: GIT_TIMEOUT_MS,
        maxBuffer: GIT_MAX_BUFFER,
        windowsHide: true,
      },
      (error, stdout, stderr) => {
        resolveDone({ ok: !error, stdout: String(stdout), stderr: String(stderr) });
      },
    );
  });
}

async function resolveGitRoot(workspace: string, config: ParityOpsConfig): Promise<string | null> {
  const root = resolveWorkspaceRoot(workspace, config.offLimits);
  const top = await runGit(root, ["rev-parse", "--show-toplevel"], config.env);
  if (!top.ok || !top.stdout.trim()) return null;
  try {
    const resolved = realpathSync(top.stdout.trim());
    if (!statSync(resolved).isDirectory()) return null;
    if (config.offLimits?.(resolved)) {
      throw new DeviceRefused("off_limits", `Workspace repository is off-limits: ${workspace}`);
    }
    return resolved;
  } catch (error) {
    if (error instanceof DeviceRefused) throw error;
    return null;
  }
}

// --- checkpoints ----------------------------------------------------------------------------

async function checkpointSnapshot(
  params: CodeCheckpointSnapshotParams,
  config: ParityOpsConfig,
): Promise<CodeCheckpointSnapshotResult> {
  const repoRoot = await resolveGitRoot(params.workspace, config);
  if (repoRoot === null) return { tree_sha: null };

  const tmpDir = mkdtempSync(join(tmpdir(), "atlas-ckpt-"));
  const tmpIndex = join(tmpDir, "index");
  try {
    const hasHead = (
      await runGit(repoRoot, ["rev-parse", "--verify", "--quiet", "HEAD"], config.env)
    ).ok;
    if (hasHead) {
      const readTree = await runGit(repoRoot, ["read-tree", "HEAD"], config.env, tmpIndex);
      if (!readTree.ok) return { tree_sha: null };
    }
    const added = await runGit(repoRoot, ["add", "-A"], config.env, tmpIndex);
    if (!added.ok) return { tree_sha: null };
    const written = await runGit(repoRoot, ["write-tree"], config.env, tmpIndex);
    if (!written.ok) return { tree_sha: null };
    const sha = written.stdout.trim();
    return { tree_sha: TREE_SHA_RE.test(sha) ? sha : null };
  } finally {
    rmSync(tmpDir, { recursive: true, force: true });
  }
}

function parseUntrackedPaths(rawStatus: string): string[] {
  const tokens = rawStatus.split("\0");
  const untracked: string[] = [];
  let idx = 0;
  while (idx < tokens.length) {
    const entry = tokens[idx] ?? "";
    idx += 1;
    if (entry.length < 4) continue;
    const code = entry.slice(0, 2);
    const rel = entry.slice(3);
    if (code === "??") {
      untracked.push(rel);
    } else if (code.includes("R") || code.includes("C")) {
      idx += 1;
    }
  }
  return untracked;
}

function pruneEmptyParents(start: string, stopAt: string): void {
  let cursor = start;
  while (cursor !== stopAt && isWithinDirectory(stopAt, cursor)) {
    try {
      rmdirSync(cursor);
    } catch {
      break;
    }
    const parent = dirname(cursor);
    if (parent === cursor) break;
    cursor = parent;
  }
}

function removeExtraPath(repoRoot: string, relPath: string): boolean {
  if (!relPath || isAbsolute(relPath)) return false;
  const parts = relPath.split(/[\\/]+/);
  if (parts.includes(".git") || parts.includes("..")) return false;
  const target = join(repoRoot, relPath);
  let parentReal: string;
  try {
    parentReal = realpathSync(dirname(target));
  } catch {
    return false;
  }
  if (!isWithinDirectory(repoRoot, parentReal)) return false;
  let stat: ReturnType<typeof lstatSync>;
  try {
    stat = lstatSync(target);
  } catch {
    return false;
  }
  if (stat.isSymbolicLink() || stat.isFile()) {
    unlinkSync(target);
    pruneEmptyParents(dirname(target), repoRoot);
    return true;
  }
  if (stat.isDirectory()) {
    rmSync(target, { recursive: true, force: true });
    pruneEmptyParents(dirname(target), repoRoot);
    return true;
  }
  return false;
}

async function checkpointRestore(
  params: CodeCheckpointRestoreParams,
  config: ParityOpsConfig,
): Promise<CodeCheckpointRestoreResult> {
  const treeSha = params.tree_sha.trim();
  if (!TREE_SHA_RE.test(treeSha)) {
    throw new DeviceRefused("bad_request", `Invalid checkpoint tree SHA: ${params.tree_sha}`);
  }
  const repoRoot = await resolveGitRoot(params.workspace, config);
  if (repoRoot === null) {
    throw new DeviceRefused("bad_request", "Workspace is not inside a git repository.");
  }
  const objType = await runGit(repoRoot, ["cat-file", "-t", treeSha], config.env);
  if (!objType.ok || objType.stdout.trim() !== "tree") {
    throw new DeviceRefused(
      "bad_request",
      `Checkpoint tree ${treeSha.slice(0, 12)} is not available in git.`,
    );
  }

  const tmpDir = mkdtempSync(join(tmpdir(), "atlas-ckpt-"));
  const tmpIndex = join(tmpDir, "index");
  try {
    const readTree = await runGit(repoRoot, ["read-tree", treeSha], config.env, tmpIndex);
    if (!readTree.ok) {
      throw new DeviceRefused("failed", readTree.stderr.trim() || "git read-tree failed.");
    }
    const status = await runGit(
      repoRoot,
      ["status", "--porcelain=v1", "-z", "-uall"],
      config.env,
      tmpIndex,
    );
    if (!status.ok) {
      throw new DeviceRefused("failed", status.stderr.trim() || "git status failed.");
    }
    let removed = 0;
    for (const relPath of parseUntrackedPaths(status.stdout)) {
      if (removeExtraPath(repoRoot, relPath)) {
        removed += 1;
      }
    }
    const checkout = await runGit(repoRoot, ["checkout-index", "-a", "-f"], config.env, tmpIndex);
    if (!checkout.ok) {
      throw new DeviceRefused("failed", checkout.stderr.trim() || "git checkout-index failed.");
    }
    const summary =
      removed > 0
        ? `Restored workspace to tree ${treeSha.slice(0, 12)} (removed ${removed} added file(s)).`
        : `Restored workspace to tree ${treeSha.slice(0, 12)}.`;
    return { summary };
  } finally {
    rmSync(tmpDir, { recursive: true, force: true });
  }
}

// --- diff snapshot --------------------------------------------------------------------------

function untrackedPreviews(repoRoot: string, statusText: string, config: ParityOpsConfig): string {
  const sections: string[] = [];
  for (const line of statusText.split(/\r?\n/)) {
    if (!line.startsWith("?? ")) continue;
    const relStr = line.slice(3).trim();
    if (!relStr || relStr.startsWith(".atlas-code/")) continue;
    let resolved: string;
    try {
      resolved = resolveWorkspacePath(repoRoot, relStr, {
        mustExist: true,
        offLimits: config.offLimits,
      }).real;
      if (!statSync(resolved).isFile()) continue;
    } catch {
      continue;
    }
    let raw: Buffer;
    try {
      raw = readFileSync(resolved);
    } catch {
      continue;
    }
    if (raw.subarray(0, 4096).includes(0)) continue;
    const body = raw.subarray(0, MAX_UNTRACKED_PREVIEW_BYTES).toString("utf8");
    const note =
      raw.length > MAX_UNTRACKED_PREVIEW_BYTES ? "\n...[untracked file truncated]..." : "";
    sections.push(`diff --git a/${relStr} b/${relStr}\nnew file\n${body}${note}`);
    if (sections.length >= MAX_UNTRACKED_PREVIEW_FILES) break;
  }
  return sections.join("\n\n");
}

async function diffSnapshot(
  params: CodeDiffSnapshotParams,
  config: ParityOpsConfig,
): Promise<CodeDiffSnapshotResult> {
  const repoRoot = await resolveGitRoot(params.workspace, config);
  if (repoRoot === null) {
    return { branch: "", status_short: "", diff: "", truncated: false };
  }
  const maxDiffChars = Math.max(1000, params.max_diff_chars ?? DEFAULT_MAX_DIFF_CHARS);
  const [branchProc, statusProc, headProc] = await Promise.all([
    runGit(repoRoot, ["rev-parse", "--abbrev-ref", "HEAD"], config.env),
    runGit(repoRoot, ["status", "--short"], config.env),
    runGit(repoRoot, ["rev-parse", "--verify", "--quiet", "HEAD"], config.env),
  ]);
  const branch = branchProc.ok ? branchProc.stdout.trim() : "";
  const statusShort = statusProc.ok ? statusProc.stdout.trimEnd() : "";
  const diffArgs = headProc.ok
    ? ["diff", "--no-ext-diff", "HEAD", "--", ".", ":!.atlas-code"]
    : ["diff", "--no-ext-diff", "--", ".", ":!.atlas-code"];
  const diffProc = await runGit(repoRoot, diffArgs, config.env);
  const diffParts = [
    diffProc.ok ? diffProc.stdout.trim() : "",
    untrackedPreviews(repoRoot, statusShort, config),
  ].filter(Boolean);
  let combined = diffParts.join("\n\n");
  const truncated = combined.length > maxDiffChars;
  if (truncated) {
    const head = Math.floor((maxDiffChars * 3) / 4);
    const tail = Math.max(0, maxDiffChars - head - 48);
    const omitted = combined.length - head - tail;
    const tailSlice = tail > 0 ? combined.slice(-tail) : "";
    combined = `${combined.slice(0, head)}\n...[diff omitted ${omitted.toLocaleString("en-US")} chars]...\n${tailSlice}`;
  }
  return { branch, status_short: statusShort, diff: combined, truncated };
}

// --- archive segment ------------------------------------------------------------------------

function nextSegmentFileName(transcriptsDir: string): string {
  let highest = 0;
  for (const name of readdirSync(transcriptsDir)) {
    if (!name.startsWith("segment-") || !name.endsWith(".jsonl")) continue;
    const stem = name.slice("segment-".length, -".jsonl".length);
    if (/^\d+$/.test(stem)) {
      highest = Math.max(highest, Number.parseInt(stem, 10));
    }
  }
  return `segment-${String(highest + 1).padStart(3, "0")}.jsonl`;
}

async function archiveSegment(
  params: CodeArchiveSegmentParams,
  config: ParityOpsConfig,
): Promise<CodeArchiveSegmentResult> {
  const root = resolveWorkspaceRoot(params.workspace, config.offLimits);
  const lines = params.lines ?? [];
  if (lines.length === 0) return { path: null };

  const transcriptsResolved = resolveWorkspacePath(root, ".atlas-code/transcripts", {
    offLimits: config.offLimits,
  });
  mkdirSync(transcriptsResolved.real, { recursive: true });
  const fileName = nextSegmentFileName(transcriptsResolved.real);
  const target = resolveWorkspacePath(root, `.atlas-code/transcripts/${fileName}`, {
    offLimits: config.offLimits,
  });
  writeFileSync(target.real, `${lines.join("\n")}\n`, "utf8");
  return { path: target.relative };
}

// --- isolated task worktrees ----------------------------------------------------------------

function slugify(text: string, fallback: string, maxChars: number = MAX_SLUG_CHARS): string {
  let cleaned = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  if (cleaned.length > maxChars) {
    cleaned = cleaned.slice(0, maxChars).replace(/-+$/, "");
  }
  return cleaned || fallback;
}

async function worktreeCreate(
  params: CodeWorktreeCreateParams,
  config: ParityOpsConfig,
): Promise<CodeWorktreeCreateResult> {
  const repoRoot = await resolveGitRoot(params.workspace, config);
  if (repoRoot === null) {
    throw new DeviceRefused(
      "bad_request",
      `Workspace is not inside a git repository: ${params.workspace}`,
    );
  }
  const headProc = await runGit(repoRoot, ["rev-parse", "--verify", "HEAD"], config.env);
  const baseHead = headProc.stdout.trim();
  if (!headProc.ok || !baseHead) {
    throw new DeviceRefused(
      "bad_request",
      "Git repository has no valid HEAD commit to branch from.",
    );
  }

  const slug = slugify(params.description, "task");
  const suffix = slugify(params.token.slice(0, 8), "worktree", 8);
  const branch = `atlas/task-${slug}-${suffix}`;
  const worktreesDir = join(dirname(repoRoot), WORKTREES_DIR_NAME);
  if (config.offLimits?.(worktreesDir)) {
    throw new DeviceRefused("off_limits", `Worktrees directory is off-limits: ${worktreesDir}`);
  }
  mkdirSync(worktreesDir, { recursive: true });
  const dest = join(worktreesDir, `${basename(repoRoot)}-${slug}-${suffix}`);
  if (config.offLimits?.(dest)) {
    throw new DeviceRefused("off_limits", `Worktree destination is off-limits: ${dest}`);
  }

  const added = await runGit(repoRoot, ["worktree", "add", "-b", branch, dest, "HEAD"], config.env);
  if (!added.ok) {
    const detail = added.stderr.trim() || added.stdout.trim() || "git worktree add failed.";
    throw new DeviceRefused("failed", detail);
  }
  const resolvedDest = existsSync(dest) ? realpathSync(dest) : resolve(dest);
  return {
    parent_workspace: repoRoot,
    worktree_path: resolvedDest,
    branch,
    base_head: baseHead,
  };
}

function changedFiles(statusLines: string[]): string[] {
  const files: string[] = [];
  for (const line of statusLines) {
    const pathText = line.length > 3 ? line.slice(3).trim() : line.trim();
    if (pathText) files.push(pathText);
  }
  return files;
}

async function buildChangeSummary(
  wtPath: string,
  baseHead: string,
  statusLines: string[],
  env: Record<string, string | undefined>,
): Promise<string> {
  const parts: string[] = [];
  const revCount = await runGit(wtPath, ["rev-list", "--count", `${baseHead}..HEAD`], env);
  const commitsAhead = revCount.ok ? Number.parseInt(revCount.stdout.trim(), 10) || 0 : 0;
  if (commitsAhead > 0) {
    const noun = commitsAhead === 1 ? "commit" : "commits";
    const stat = await runGit(wtPath, ["diff", "--shortstat", `${baseHead}..HEAD`], env);
    const statText = stat.ok ? stat.stdout.trim() : "";
    parts.push(
      statText
        ? `${commitsAhead} ${noun} ahead of base (${statText})`
        : `${commitsAhead} ${noun} ahead of base`,
    );
  }
  if (statusLines.length > 0) {
    const files = changedFiles(statusLines);
    const shown = files.slice(0, MAX_SUMMARY_FILES).join(", ");
    const extra =
      files.length > MAX_SUMMARY_FILES ? ` (+${files.length - MAX_SUMMARY_FILES} more)` : "";
    parts.push(`uncommitted changes in ${files.length} file(s): ${shown}${extra}`);
  }
  return parts.length > 0 ? parts.join("; ") : "Worktree has changes.";
}

async function worktreeFinalize(
  params: CodeWorktreeFinalizeParams,
  config: ParityOpsConfig,
): Promise<CodeWorktreeFinalizeResult> {
  const parentRoot = resolveWorkspaceRoot(params.parent_workspace, config.offLimits);
  if (!params.worktree_path || params.worktree_path.includes("\0")) {
    throw new DeviceRefused("bad_request", "Worktree path is invalid.");
  }
  const candidate = resolve(params.worktree_path);
  if (config.offLimits?.(candidate)) {
    throw new DeviceRefused("off_limits", `Worktree path is off-limits: ${params.worktree_path}`);
  }
  if (!existsSync(candidate)) {
    return {
      worktree_path: candidate,
      branch: params.branch,
      changed: false,
      cleaned: true,
      summary: "Worktree already removed.",
    };
  }
  const wtReal = realpathSync(candidate);
  if (config.offLimits?.(wtReal)) {
    throw new DeviceRefused("off_limits", `Worktree path is off-limits: ${params.worktree_path}`);
  }
  if (wtReal === parentRoot) {
    throw new DeviceRefused("bad_request", "Refusing to finalize the parent repository root.");
  }

  const [statusProc, headProc] = await Promise.all([
    runGit(wtReal, ["status", "--porcelain"], config.env),
    runGit(wtReal, ["rev-parse", "HEAD"], config.env),
  ]);
  if (!statusProc.ok || !headProc.ok) {
    const detail =
      statusProc.stderr.trim() ||
      headProc.stderr.trim() ||
      statusProc.stdout.trim() ||
      headProc.stdout.trim() ||
      "git check failed.";
    return {
      worktree_path: wtReal,
      branch: params.branch,
      changed: true,
      cleaned: false,
      summary: `Could not verify worktree status: ${detail}`,
    };
  }
  const statusLines = statusProc.stdout.split(/\r?\n/).filter((line) => line.trim().length > 0);
  const currentHead = headProc.stdout.trim();

  if (statusLines.length === 0 && params.base_head.length > 0 && currentHead === params.base_head) {
    const removed = await runGit(parentRoot, ["worktree", "remove", "--force", wtReal], config.env);
    if (!removed.ok || existsSync(wtReal)) {
      const detail =
        removed.stderr.trim() || removed.stdout.trim() || "git worktree remove failed.";
      return {
        worktree_path: wtReal,
        branch: params.branch,
        changed: false,
        cleaned: false,
        summary: `No changes made, but failed to remove temporary worktree: ${detail}`,
      };
    }
    const deletedBranch = await runGit(parentRoot, ["branch", "-D", params.branch], config.env);
    if (!deletedBranch.ok) {
      const detail =
        deletedBranch.stderr.trim() || deletedBranch.stdout.trim() || "git branch -D failed.";
      return {
        worktree_path: wtReal,
        branch: params.branch,
        changed: false,
        cleaned: false,
        summary: `Removed temporary worktree, but failed to delete branch: ${detail}`,
      };
    }
    return {
      worktree_path: wtReal,
      branch: params.branch,
      changed: false,
      cleaned: true,
      summary: "No changes made; removed temporary worktree.",
    };
  }

  return {
    worktree_path: wtReal,
    branch: params.branch,
    changed: true,
    cleaned: false,
    summary: await buildChangeSummary(wtReal, params.base_head, statusLines, config.env),
  };
}

/** Creates the 6 remote-parity Atlas Code device handlers on Electron desktop. */
export function createParityOps(config: ParityOpsConfig): CodeParityHandlers {
  return {
    "code.checkpoint_snapshot": (params) => checkpointSnapshot(params, config),
    "code.checkpoint_restore": (params) => checkpointRestore(params, config),
    "code.diff_snapshot": (params) => diffSnapshot(params, config),
    "code.archive_segment": (params) => archiveSegment(params, config),
    "code.worktree_create": (params) => worktreeCreate(params, config),
    "code.worktree_finalize": (params) => worktreeFinalize(params, config),
  };
}
