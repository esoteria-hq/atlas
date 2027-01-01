// Safe hunk revert and secondary worktree merge for Electron desktop code-tools git handlers.
// Mirrors `revert_hunk` and `merge_worktree` in atlas/api/code_git_ops.py.
import { spawn } from "node:child_process";
import { realpathSync } from "node:fs";
import { homedir } from "node:os";
import { isAbsolute, join, resolve } from "node:path";
import type { CodeGitWorktreeEntry } from "../../contract/generated";
import { DeviceRefused } from "../device/asks";
import { resolveWorkspacePath } from "./workspace";

const HUNK_HEADER_RE = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;

interface HunkMergeRan {
  ok: boolean;
  stdout: string;
  stderr: string;
}

type HunkMergeGit = (args: readonly string[], timeoutMs?: number) => Promise<HunkMergeRan>;

interface HunkMergeDeps {
  root: string;
  git: HunkMergeGit;
  gitFor: (dir: string) => HunkMergeGit;
  env: Record<string, string | undefined>;
  offLimits?: ((real: string) => boolean) | undefined;
  parseWorktrees: (raw: string) => CodeGitWorktreeEntry[];
  validBranch: (git: HunkMergeGit, branch: string | null | undefined) => Promise<string>;
  currentBranch: (git: HunkMergeGit) => Promise<string | null>;
  headSha: (git: HunkMergeGit) => Promise<string | null>;
  failure: (ran: HunkMergeRan) => string;
}

function expandHome(raw: string): string {
  if (raw === "~") return homedir();
  if (raw.startsWith("~/") || raw.startsWith("~\\")) return join(homedir(), raw.slice(2));
  return raw;
}

function normalizePath(pathValue: string): string {
  let normalized: string;
  try {
    normalized = realpathSync(pathValue);
  } catch {
    normalized = resolve(pathValue);
  }
  return process.platform === "win32" ? normalized.toLowerCase() : normalized;
}

function checkedPatchPath(
  root: string,
  rawPath: string,
  prefix: string,
  offLimits?: ((real: string) => boolean) | undefined,
): string | null {
  const part = (rawPath.split("\t", 1)[0] ?? "").trim();
  if (part === "/dev/null") return null;
  if (!part || part.startsWith('"')) {
    throw new DeviceRefused("bad_request", `Invalid patch target path: '${part}'.`);
  }
  const candidate = part.startsWith(prefix) ? part.slice(prefix.length) : part;
  const segments = candidate.split("/");
  const bad =
    !candidate ||
    candidate.startsWith("/") ||
    candidate.startsWith("\\") ||
    candidate.startsWith("-") ||
    candidate.includes("\\") ||
    isAbsolute(candidate) ||
    segments.includes("..");
  if (bad) {
    throw new DeviceRefused("bad_request", `Patch target '${part}' escapes the workspace.`);
  }
  return resolveWorkspacePath(root, candidate, { offLimits }).relative;
}

function stepHunkBudget(line: string, oldRem: number, newRem: number): [number, number] {
  if (line.startsWith("+")) return [oldRem, Math.max(0, newRem - 1)];
  if (line.startsWith("-")) return [Math.max(0, oldRem - 1), newRem];
  if (line.startsWith("\\")) return [oldRem, newRem];
  return [Math.max(0, oldRem - 1), Math.max(0, newRem - 1)];
}

function validatePatch(
  root: string,
  patch: string | null | undefined,
  offLimits?: ((real: string) => boolean) | undefined,
): { text: string; targets: string[] } {
  const raw = patch ?? "";
  if (!raw.trim() || raw.includes("\0")) {
    throw new DeviceRefused("bad_request", "Provide a valid unified diff patch to revert.");
  }
  const lines = raw.split(/\r?\n/);
  const first = lines.find((line) => line.trim().length > 0) ?? "";
  if (!first.startsWith("diff --git ") && !first.startsWith("--- ")) {
    throw new DeviceRefused("bad_request", "Patch must start with valid unified diff headers.");
  }
  const seen = new Set<string>();
  const targets: string[] = [];
  let oldRem = 0;
  let newRem = 0;
  for (const line of lines) {
    if (oldRem > 0 || newRem > 0) {
      [oldRem, newRem] = stepHunkBudget(line, oldRem, newRem);
      continue;
    }
    const match = HUNK_HEADER_RE.exec(line);
    if (match) {
      seen.add("hunk");
      oldRem = match[2] !== undefined ? Number.parseInt(match[2], 10) : 1;
      newRem = match[4] !== undefined ? Number.parseInt(match[4], 10) : 1;
      continue;
    }
    if (line.startsWith("--- ")) {
      seen.add("minus");
      const rel = checkedPatchPath(root, line.slice(4), "a/", offLimits);
      if (rel) targets.push(rel);
    } else if (line.startsWith("+++ ")) {
      seen.add("plus");
      const rel = checkedPatchPath(root, line.slice(4), "b/", offLimits);
      if (rel) targets.push(rel);
    } else if (/^(?:rename|copy) (?:from|to) /.test(line)) {
      const rest = line.replace(/^(?:rename|copy) (?:from|to) /, "");
      const rel = checkedPatchPath(root, rest, "", offLimits);
      if (rel) targets.push(rel);
    }
  }
  if (!seen.has("minus") || !seen.has("plus") || !seen.has("hunk") || targets.length === 0) {
    throw new DeviceRefused(
      "bad_request",
      "Patch must include valid ---/+++ headers, target paths, and a @@ hunk.",
    );
  }
  return { text: raw.endsWith("\n") ? raw : `${raw}\n`, targets: [...new Set(targets)] };
}

function runGitWithStdin(
  root: string,
  args: readonly string[],
  stdinText: string,
  env: Record<string, string | undefined>,
): Promise<HunkMergeRan> {
  return new Promise((resolveDone) => {
    const child = spawn("git", ["-c", "core.quotePath=false", "-c", "color.ui=never", ...args], {
      cwd: root,
      env: { ...env, GIT_TERMINAL_PROMPT: "0", GIT_OPTIONAL_LOCKS: "0", LC_ALL: "C" },
      windowsHide: true,
    });
    const stdoutChunks: Buffer[] = [];
    const stderrChunks: Buffer[] = [];
    child.stdout.on("data", (chunk: Buffer) => {
      stdoutChunks.push(chunk);
    });
    child.stderr.on("data", (chunk: Buffer) => {
      stderrChunks.push(chunk);
    });
    child.on("error", (error) => {
      resolveDone({
        ok: false,
        stdout: Buffer.concat(stdoutChunks).toString("utf8"),
        stderr: error.message,
      });
    });
    child.on("close", (code) => {
      resolveDone({
        ok: code === 0,
        stdout: Buffer.concat(stdoutChunks).toString("utf8"),
        stderr: Buffer.concat(stderrChunks).toString("utf8"),
      });
    });
    child.stdin.end(stdinText, "utf8");
  });
}

export async function revertHunk(deps: HunkMergeDeps, patch: string | null | undefined) {
  const { text, targets } = validatePatch(deps.root, patch, deps.offLimits);
  const prefix = (await deps.git(["rev-parse", "--show-prefix"])).stdout.trim().replace(/\/+$/, "");
  const dirArgs = prefix ? ["--directory", prefix] : [];
  const ran = await runGitWithStdin(
    deps.root,
    ["apply", "--reverse", "--unidiff-zero", ...dirArgs, "-"],
    text,
    deps.env,
  );
  if (!ran.ok) {
    throw new DeviceRefused("bad_request", `Could not revert hunk: ${deps.failure(ran)}`);
  }
  return {
    ok: true,
    summary: `Reverted hunk in ${targets.join(", ")}.`,
  };
}

export async function mergeWorktree(
  deps: HunkMergeDeps,
  branch: string | null | undefined,
  worktreePath: string | null | undefined,
) {
  const listed = await deps.git(["worktree", "list", "--porcelain"]);
  if (!listed.ok) throw new DeviceRefused("bad_request", deps.failure(listed));
  const entries = deps.parseWorktrees(listed.stdout);
  const mainWt = entries.find((entry) => entry.is_main && !entry.is_bare);
  if (!mainWt) {
    throw new DeviceRefused("bad_request", "Could not locate the main worktree for this repo.");
  }
  const mainPath = normalizePath(mainWt.path);
  const mainGit = deps.gitFor(mainPath);
  const mainBranch = mainWt.branch || (await deps.currentBranch(mainGit));
  if (!mainBranch) {
    throw new DeviceRefused(
      "bad_request",
      "Main worktree is on a detached HEAD; check out a branch first.",
    );
  }
  const rawWt = (worktreePath ?? "").trim();
  let targetBranch: string;
  let targetWt: CodeGitWorktreeEntry | undefined;
  if (rawWt) {
    const key = normalizePath(expandHome(rawWt));
    targetWt = entries.find((entry) => normalizePath(entry.path) === key);
    if (!targetWt) {
      throw new DeviceRefused(
        "bad_request",
        `'${rawWt}' isn't an attached worktree of this repository.`,
      );
    }
    if (targetWt.is_main) {
      throw new DeviceRefused("bad_request", "Refusing to merge the main worktree into itself.");
    }
    targetBranch = await deps.validBranch(deps.git, (branch ?? "").trim() || targetWt.branch);
  } else {
    targetBranch = await deps.validBranch(deps.git, branch);
    targetWt = entries.find((entry) => entry.branch === targetBranch);
  }
  if (targetBranch === mainBranch || targetWt?.is_main) {
    throw new DeviceRefused("bad_request", `Refusing to merge '${targetBranch}' into itself.`);
  }
  if (!(await mainGit(["show-ref", "--verify", "--quiet", `refs/heads/${targetBranch}`])).ok) {
    throw new DeviceRefused("bad_request", `Branch '${targetBranch}' does not exist.`);
  }
  if (targetWt) {
    const wtStatus = await deps.gitFor(targetWt.path)(["status", "--porcelain"]);
    if (!wtStatus.ok || wtStatus.stdout.trim()) {
      throw new DeviceRefused(
        "bad_request",
        `Worktree for ${targetBranch} has uncommitted changes; commit or discard them first.`,
      );
    }
  }
  const mainStatus = await mainGit(["status", "--porcelain"]);
  if (!mainStatus.ok || mainStatus.stdout.trim()) {
    throw new DeviceRefused(
      "bad_request",
      `Main worktree (${mainBranch}) has uncommitted changes; commit or discard them first.`,
    );
  }
  const ran = await mainGit([
    "merge",
    "--no-ff",
    "-m",
    `Merge branch '${targetBranch}' into ${mainBranch}`,
    targetBranch,
  ]);
  if (!ran.ok) {
    const unmerged = await mainGit(["diff", "--name-only", "--diff-filter=U"]);
    const conflicts = unmerged.stdout
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    const merging = (await mainGit(["rev-parse", "--verify", "--quiet", "MERGE_HEAD"])).ok;
    if (conflicts.length > 0 || merging) {
      await mainGit(["merge", "--abort"]);
    }
    if (conflicts.length > 0) {
      throw new DeviceRefused(
        "bad_request",
        `Merge conflict merging ${targetBranch} into ${mainBranch} in ${conflicts.join(", ")}. Merge was aborted cleanly.`,
      );
    }
    throw new DeviceRefused(
      "bad_request",
      `Failed to merge ${targetBranch} into ${mainBranch}: ${deps.failure(ran)}`,
    );
  }
  return {
    ok: true,
    branch: targetBranch,
    worktree_path: mainPath,
    commit_sha: await deps.headSha(mainGit),
    summary: `Merged ${targetBranch} into ${mainBranch}.`,
  };
}
