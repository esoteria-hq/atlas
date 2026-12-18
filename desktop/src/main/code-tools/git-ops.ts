// Atlas Code git workspace handlers (`code.git_status`, `code.git_diff`, `code.git_worktrees`,
// `code.git_action`): git runs as an argument list (never a shell) inside a validated workspace,
// and every path the user names must resolve strictly inside it. Mirrors
// atlas/api/code_git_ops.py.
import { execFile } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { devNull, tmpdir } from "node:os";
import { join } from "node:path";
import type {
  CodeGitActionKind,
  CodeGitActionParams,
  CodeGitActionResult,
  CodeGitDiffResult,
  CodeGitFileEntry,
  CodeGitFileStatus,
  CodeGitStatusResult,
  CodeGitWorktreeEntry,
  CodeGitWorktreesResult,
} from "../../contract/generated";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { resolveWorkspacePath, resolveWorkspaceRoot } from "./workspace";

const MAX_DIFF_CHARS = 200_000;
const MAX_STATUS_FILES = 2_000;
const MAX_COUNTED_BYTES = 2 * 1024 * 1024;
const GIT_TIMEOUT_MS = 20_000;
const GIT_MAX_BUFFER = 16 * 1024 * 1024;

type CodeGitHandlers = Pick<
  DeviceHandlers,
  "code.git_status" | "code.git_diff" | "code.git_worktrees" | "code.git_action"
>;

interface GitOpsConfig {
  env: Record<string, string | undefined>;
  offLimits?: ((real: string) => boolean) | undefined;
}

interface Ran {
  ok: boolean;
  stdout: string;
  stderr: string;
}

type Git = (args: readonly string[]) => Promise<Ran>;

function gitIn(root: string, env: Record<string, string | undefined>): Git {
  const gitEnv = { ...env, GIT_TERMINAL_PROMPT: "0", GIT_OPTIONAL_LOCKS: "0", LC_ALL: "C" };
  return (args) =>
    new Promise((resolve) => {
      execFile(
        "git",
        ["-c", "core.quotePath=false", "-c", "color.ui=never", ...args],
        {
          cwd: root,
          env: gitEnv,
          timeout: GIT_TIMEOUT_MS,
          maxBuffer: GIT_MAX_BUFFER,
          windowsHide: true,
        },
        (error, stdout, stderr) => {
          resolve({ ok: !error, stdout: String(stdout), stderr: String(stderr) });
        },
      );
    });
}

function failure(ran: Ran): string {
  const lines = (ran.stderr || ran.stdout).trim().split("\n");
  return lines[lines.length - 1]?.trim() || "git failed.";
}

async function repoGit(workspace: string, config: GitOpsConfig): Promise<[string, Git]> {
  const root = resolveWorkspaceRoot(workspace, config.offLimits);
  const git = gitIn(root, config.env);
  if (!(await git(["rev-parse", "--is-inside-work-tree"])).ok) {
    throw new DeviceRefused("bad_request", `${root} isn't inside a git repository.`);
  }
  return [root, git];
}

function inside(root: string, raw: string, config: GitOpsConfig): string {
  return resolveWorkspacePath(root, raw, { offLimits: config.offLimits }).relative;
}

async function headSha(git: Git): Promise<string | null> {
  const ran = await git(["rev-parse", "--verify", "--quiet", "HEAD"]);
  return ran.ok ? ran.stdout.trim() || null : null;
}

// --- status ---------------------------------------------------------------------------------

function parseBranchHeader(header: string): [string | null, number, number] {
  const text = header.replace(/^## /, "");
  for (const unborn of ["No commits yet on ", "Initial commit on "]) {
    if (text.startsWith(unborn)) return [text.slice(unborn.length).trim() || null, 0, 0];
  }
  const [name = "", tracking = ""] = text.split(" [", 2);
  const branch = (name.split("...", 1)[0] ?? "").trim();
  const detached = !branch || branch.startsWith("HEAD (no branch)");
  const ahead = /ahead (\d+)/.exec(tracking);
  const behind = /behind (\d+)/.exec(tracking);
  return [detached ? null : branch, Number(ahead?.[1] ?? 0), Number(behind?.[1] ?? 0)];
}

const LETTERS: Readonly<Record<string, CodeGitFileStatus>> = {
  M: "M",
  A: "A",
  D: "D",
  R: "R",
  C: "C",
  U: "U",
  T: "T",
};

/** One letter for a porcelain `XY`: `??` untracked, `U` unmerged (either side `U`, or both added
 * or both deleted), else the index's letter, or the worktree's when the index is clean. */
function statusLetter(x: string, y: string): CodeGitFileStatus {
  if (x === "?" && y === "?") return "??";
  if (x === "U" || y === "U" || (x === y && (x === "A" || x === "D"))) return "U";
  const letter = x !== " " ? x : y;
  return LETTERS[letter] ?? "M";
}

function statusEntries(raw: string, prefix: string): CodeGitFileEntry[] {
  const parts = raw.split("\0");
  const files: CodeGitFileEntry[] = [];
  let index = 0;
  while (index < parts.length && files.length < MAX_STATUS_FILES) {
    const entry = parts[index] ?? "";
    index += 1;
    if (entry.length < 4 || entry.startsWith("## ")) continue;
    const x = entry[0] ?? " ";
    const y = entry[1] ?? " ";
    const path = entry.slice(3);
    if (x === "R" || x === "C") index += 1; // the rename's source path follows as its own field
    const untracked = x === "?" && y === "?";
    files.push({
      path: path.startsWith(prefix) ? path.slice(prefix.length) : path,
      status: statusLetter(x, y),
      staged: !untracked && x !== " ",
      unstaged: !untracked && y !== " ",
      untracked,
    });
  }
  return files;
}

async function numstat(git: Git, cached: boolean): Promise<Map<string, [number, number]>> {
  const args = ["diff", "--numstat", "--relative", "--no-renames", "--no-ext-diff", "-z"];
  const ran = await git(cached ? [...args, "--cached"] : args);
  const counts = new Map<string, [number, number]>();
  if (!ran.ok) return counts;
  for (const record of ran.stdout.split("\0")) {
    const [added = "", removed = "", ...rest] = record.split("\t");
    const path = rest.join("\t");
    if (!path) continue;
    counts.set(path, [Number.parseInt(added, 10) || 0, Number.parseInt(removed, 10) || 0]);
  }
  return counts;
}

function countedLines(path: string): number {
  try {
    const stat = statSync(path);
    if (!stat.isFile() || stat.size > MAX_COUNTED_BYTES) return 0;
    const data = readFileSync(path);
    if (data.subarray(0, 8192).includes(0)) return 0;
    let lines = 0;
    for (const byte of data) if (byte === 0x0a) lines += 1;
    return data.length > 0 && data[data.length - 1] !== 0x0a ? lines + 1 : lines;
  } catch {
    return 0;
  }
}

async function withCounts(
  root: string,
  git: Git,
  files: CodeGitFileEntry[],
): Promise<CodeGitFileEntry[]> {
  const [staged, unstaged] = await Promise.all([numstat(git, true), numstat(git, false)]);
  return files.map((entry) => {
    if (entry.untracked)
      return { ...entry, added: countedLines(join(root, entry.path)), removed: 0 };
    const first = staged.get(entry.path) ?? [0, 0];
    const second = unstaged.get(entry.path) ?? [0, 0];
    return { ...entry, added: first[0] + second[0], removed: first[1] + second[1] };
  });
}

async function gitStatus(workspace: string, config: GitOpsConfig): Promise<CodeGitStatusResult> {
  const [root, git] = await repoGit(workspace, config);
  const prefix = (await git(["rev-parse", "--show-prefix"])).stdout.trim();
  const ran = await git([
    "status",
    "--porcelain=v1",
    "-b",
    "-z",
    "--untracked-files=all",
    "--",
    ".",
  ]);
  if (!ran.ok) throw new DeviceRefused("bad_request", failure(ran));
  const header = ran.stdout.split("\0", 1)[0] ?? "";
  const [branch, ahead, behind] = header.startsWith("## ")
    ? parseBranchHeader(header)
    : [null, 0, 0];
  const files = await withCounts(root, git, statusEntries(ran.stdout, prefix));
  return { root, branch, head: await headSha(git), ahead, behind, dirty: files.length > 0, files };
}

// --- diff -----------------------------------------------------------------------------------

function diffLineCounts(diff: string): [number, number] {
  let added = 0;
  let removed = 0;
  for (const line of diff.split("\n")) {
    if (line.startsWith("+") && !line.startsWith("+++")) added += 1;
    else if (line.startsWith("-") && !line.startsWith("---")) removed += 1;
  }
  return [added, removed];
}

async function isUntrackedFile(root: string, git: Git, rel: string): Promise<boolean> {
  if ((await git(["ls-files", "--error-unmatch", "--", rel])).ok) return false;
  try {
    return statSync(join(root, rel)).isFile();
  } catch {
    return false;
  }
}

async function untrackedDiff(git: Git, base: readonly string[], rel: string): Promise<string> {
  // --no-index exits 1 when the files differ, so its output is read either way.
  if (process.platform !== "win32") {
    return (await git([...base, "--no-index", "--", devNull, rel])).stdout;
  }
  const dir = mkdtempSync(join(tmpdir(), "atlas-git-empty-"));
  const empty = join(dir, "empty");
  try {
    writeFileSync(empty, "");
    return (await git([...base, "--no-index", "--", empty, rel])).stdout;
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

async function gitDiff(
  workspace: string,
  path: string | null | undefined,
  staged: boolean,
  config: GitOpsConfig,
): Promise<CodeGitDiffResult> {
  const [root, git] = await repoGit(workspace, config);
  const rel = path != null ? inside(root, path, config) : null;
  const base = ["diff", "--no-color", "--no-ext-diff"];
  let text: string;
  if (rel !== null && !staged && (await isUntrackedFile(root, git, rel))) {
    text = await untrackedDiff(git, base, rel);
  } else {
    const ran = await git([
      ...base,
      "--relative",
      ...(staged ? ["--cached"] : []),
      "--",
      rel ?? ".",
    ]);
    if (!ran.ok) throw new DeviceRefused("bad_request", failure(ran));
    text = ran.stdout;
  }
  const [added, removed] = diffLineCounts(text);
  const truncated = text.length > MAX_DIFF_CHARS;
  return {
    root,
    diff: truncated ? text.slice(0, MAX_DIFF_CHARS) : text,
    added,
    removed,
    truncated,
  };
}

// --- worktrees ------------------------------------------------------------------------------

function parseWorktrees(raw: string): CodeGitWorktreeEntry[] {
  const entries: CodeGitWorktreeEntry[] = [];
  for (const block of raw.trim().split("\n\n")) {
    const fields = new Map<string, string>();
    for (const line of block.split("\n")) {
      const space = line.indexOf(" ");
      fields.set(space < 0 ? line : line.slice(0, space), space < 0 ? "" : line.slice(space + 1));
    }
    const path = fields.get("worktree");
    if (!path) continue;
    const branch = fields.get("branch");
    entries.push({
      path,
      branch: branch ? branch.replace(/^refs\/heads\//, "") : null,
      head: fields.get("HEAD") || null,
      is_main: entries.length === 0,
      is_bare: fields.has("bare"),
    });
  }
  return entries;
}

async function gitWorktrees(
  workspace: string,
  config: GitOpsConfig,
): Promise<CodeGitWorktreesResult> {
  const [root, git] = await repoGit(workspace, config);
  const [listed, branches] = await Promise.all([
    git(["worktree", "list", "--porcelain"]),
    git(["branch", "--format=%(refname:short)"]),
  ]);
  return {
    root,
    worktrees: listed.ok ? parseWorktrees(listed.stdout) : [],
    branches: branches.stdout
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean),
  };
}

// --- actions --------------------------------------------------------------------------------

async function validBranch(git: Git, branch: string | null | undefined): Promise<string> {
  const name = (branch ?? "").trim();
  const shaped = name !== "" && !name.startsWith("-") && !name.includes("@{");
  if (!shaped || !(await git(["check-ref-format", "--branch", name])).ok) {
    throw new DeviceRefused(
      "bad_request",
      `'${name || "An empty name"}' isn't a valid branch name.`,
    );
  }
  return name;
}

async function checkedExtra(
  git: Git,
  params: CodeGitActionParams,
  rels: string[],
): Promise<string> {
  if (params.action === "revert" && rels.length === 0) {
    throw new DeviceRefused(
      "bad_request",
      "Name the files to revert: revert never discards the whole workspace.",
    );
  }
  if (params.action === "commit") {
    const message = (params.message ?? "").trim();
    if (!message) throw new DeviceRefused("bad_request", "A commit needs a message.");
    return message;
  }
  if (params.action === "create_branch" || params.action === "checkout") {
    return validBranch(git, params.branch);
  }
  return "";
}

async function actionArgs(
  git: Git,
  action: CodeGitActionKind,
  rels: string[],
  extra: string,
): Promise<string[]> {
  const scope = rels.length > 0 ? rels : ["."];
  switch (action) {
    case "stage":
      return ["add", "-A", "--", ...scope];
    case "unstage":
      return (await headSha(git)) === null
        ? ["rm", "--cached", "-r", "-q", "--", ...scope]
        : ["restore", "--staged", "--", ...scope];
    case "revert":
      return ["checkout", "--", ...rels];
    case "commit":
      return ["commit", "-m", extra];
    case "create_branch":
      return ["checkout", "-b", extra];
    case "checkout":
      return ["checkout", extra, "--"];
  }
}

function summaryOf(action: CodeGitActionKind, rels: string[], extra: string): string {
  const named = rels.length > 0 ? rels.join(", ") : "all changes";
  const summaries: Record<CodeGitActionKind, string> = {
    stage: `Staged ${named}.`,
    unstage: `Unstaged ${named}.`,
    revert: `Reverted ${named}.`,
    commit: "Committed.",
    create_branch: `Created and switched to ${extra}.`,
    checkout: `Switched to ${extra}.`,
  };
  return summaries[action];
}

async function gitAction(
  params: CodeGitActionParams,
  config: GitOpsConfig,
): Promise<CodeGitActionResult> {
  const [root, git] = await repoGit(params.workspace, config);
  const rels = (params.paths ?? []).map((raw) => inside(root, raw, config));
  const extra = await checkedExtra(git, params, rels);
  const ran = await git(await actionArgs(git, params.action, rels, extra));
  if (!ran.ok) return { ok: false, action: params.action, summary: failure(ran) };
  const current = (await git(["rev-parse", "--abbrev-ref", "HEAD"])).stdout.trim() || null;
  const movesBranch = ["create_branch", "checkout", "commit"].includes(params.action);
  return {
    ok: true,
    action: params.action,
    summary: summaryOf(params.action, rels, extra),
    commit_sha: params.action === "commit" ? await headSha(git) : null,
    branch: movesBranch ? current : null,
  };
}

/** Creates the four `code.git_*` workspace handlers. */
export function createGitOps(config: GitOpsConfig): CodeGitHandlers {
  return {
    "code.git_status": (params) => gitStatus(params.workspace, config),
    "code.git_diff": (params) =>
      gitDiff(params.workspace, params.path, params.staged ?? false, config),
    "code.git_worktrees": (params) => gitWorktrees(params.workspace, config),
    "code.git_action": (params) => gitAction(params, config),
  };
}
