// Unit and integration tests for the 6 remote-parity Atlas Code desktop handlers:
// `code.checkpoint_snapshot`, `code.checkpoint_restore`, `code.diff_snapshot`,
// `code.archive_segment`, `code.worktree_create`, and `code.worktree_finalize`.
import { execFileSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  type CodeToolsPorts,
  localCodeTools,
  type LocalCodeTools,
} from "../../src/main/code-tools";
import { DeviceRefused } from "../../src/main/device/asks";

function git(cwd: string, args: string[]): string {
  return execFileSync("git", args, {
    cwd,
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "Dev",
      GIT_AUTHOR_EMAIL: "dev@example.com",
      GIT_COMMITTER_NAME: "Dev",
      GIT_COMMITTER_EMAIL: "dev@example.com",
    },
    encoding: "utf8",
  }).trim();
}

function initRepo(dir: string): void {
  mkdirSync(dir, { recursive: true });
  git(dir, ["init", "-q", "-b", "main"]);
  git(dir, ["config", "core.autocrlf", "false"]);
  writeFileSync(join(dir, "app.ts"), "export const value = 1;\n", "utf8");
  git(dir, ["add", "-A"]);
  git(dir, ["commit", "-q", "-m", "initial"]);
}

describe("Atlas Code desktop remote-parity handlers", () => {
  let sandboxRoot = "";
  let repo = "";
  let nonGit = "";
  const runners: LocalCodeTools[] = [];

  beforeEach(() => {
    sandboxRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-code-parity-")));
    repo = join(sandboxRoot, "repo");
    nonGit = join(sandboxRoot, "plain");
    initRepo(repo);
    mkdirSync(nonGit, { recursive: true });
  });

  afterEach(() => {
    for (const runner of runners.splice(0)) {
      runner.stopAll();
    }
    rmSync(sandboxRoot, { recursive: true, force: true });
  });

  function makeRunner(offLimits?: (real: string) => boolean): LocalCodeTools {
    const ports: CodeToolsPorts = {
      home: sandboxRoot,
      env: { PATH: process.env["PATH"] ?? "/usr/bin:/bin", HOME: sandboxRoot },
      shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      boxShell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      ...(offLimits !== undefined && { offLimits }),
    };
    const made = localCodeTools(ports);
    runners.push(made);
    return made;
  }

  it("snapshots and restores checkpoints using isolated temporary GIT_INDEX_FILE", async () => {
    const { handlers } = makeRunner();

    // Non-git folder returns null tree_sha.
    expect(await handlers["code.checkpoint_snapshot"]({ workspace: nonGit })).toEqual({
      tree_sha: null,
    });

    // Stage one file to verify .git/index is NOT disturbed by snapshot/restore.
    writeFileSync(join(repo, "staged.txt"), "staged content\n", "utf8");
    git(repo, ["add", "staged.txt"]);
    const indexBefore = git(repo, ["ls-files", "--stage"]);
    const headBefore = git(repo, ["rev-parse", "HEAD"]);

    const snap = await handlers["code.checkpoint_snapshot"]({ workspace: repo });
    expect(snap.tree_sha).toMatch(/^[0-9a-f]{40}$/);
    expect(git(repo, ["ls-files", "--stage"])).toBe(indexBefore);

    // Mutate tracked file and add an untracked nested file.
    writeFileSync(join(repo, "app.ts"), "export const value = 999;\n", "utf8");
    mkdirSync(join(repo, "extra", "nested"), { recursive: true });
    writeFileSync(join(repo, "extra", "nested", "temp.ts"), "export const tmp = true;\n", "utf8");

    const restored = await handlers["code.checkpoint_restore"]({
      workspace: repo,
      tree_sha: snap.tree_sha ?? "",
    });
    expect(restored.summary).toContain((snap.tree_sha ?? "").slice(0, 12));
    expect(restored.summary).toContain("removed 1 added file(s)");
    expect(readFileSync(join(repo, "app.ts"), "utf8")).toBe("export const value = 1;\n");
    expect(existsSync(join(repo, "extra", "nested", "temp.ts"))).toBe(false);
    expect(existsSync(join(repo, "extra"))).toBe(false);
    expect(git(repo, ["rev-parse", "HEAD"])).toBe(headBefore);
    expect(git(repo, ["ls-files", "--stage"])).toBe(indexBefore);

    await expect(
      handlers["code.checkpoint_restore"]({ workspace: repo, tree_sha: "not-a-sha" }),
    ).rejects.toBeInstanceOf(DeviceRefused);
  });

  it("produces diff snapshots with tracked diffs, untracked previews, and truncation", async () => {
    const { handlers } = makeRunner();

    expect(await handlers["code.diff_snapshot"]({ workspace: nonGit })).toEqual({
      branch: "",
      status_short: "",
      diff: "",
      truncated: false,
    });

    writeFileSync(join(repo, "app.ts"), "export const value = 2;\n", "utf8");
    writeFileSync(join(repo, "new-file.ts"), "export const added = 'yes';\n", "utf8");
    mkdirSync(join(repo, ".atlas-code", "outputs"), { recursive: true });
    writeFileSync(join(repo, ".atlas-code", "outputs", "ignored.txt"), "skip me\n", "utf8");

    const snap = await handlers["code.diff_snapshot"]({ workspace: repo });
    expect(snap.branch).toBe("main");
    expect(snap.status_short).toContain("app.ts");
    expect(snap.diff).toContain("-export const value = 1;");
    expect(snap.diff).toContain("+export const value = 2;");
    expect(snap.diff).toContain("new-file.ts");
    expect(snap.diff).toContain("export const added = 'yes';");
    expect(snap.diff).not.toContain("skip me");
    expect(snap.truncated).toBe(false);

    writeFileSync(join(repo, "big.ts"), `${"a".repeat(2500)}\n`, "utf8");
    const clipped = await handlers["code.diff_snapshot"]({
      workspace: repo,
      max_diff_chars: 1000,
    });
    expect(clipped.truncated).toBe(true);
    expect(clipped.diff).toContain("diff omitted");
  });

  it("preserves the leading index-status column on the first line of status_short", async () => {
    const { handlers } = makeRunner();

    writeFileSync(join(repo, "app.ts"), "export const value = 2;\n", "utf8");

    const snap = await handlers["code.diff_snapshot"]({ workspace: repo });
    expect(snap.status_short).toBe(" M app.ts");
  });

  it("archives sequential pre-compaction JSONL segments inside .atlas-code/transcripts", async () => {
    const { handlers } = makeRunner();

    expect(await handlers["code.archive_segment"]({ workspace: repo, lines: [] })).toEqual({
      path: null,
    });

    const first = await handlers["code.archive_segment"]({
      workspace: repo,
      lines: ['{"id":1,"role":"user","content":"hello"}'],
    });
    expect(first.path).toBe(".atlas-code/transcripts/segment-001.jsonl");
    expect(readFileSync(join(repo, first.path ?? ""), "utf8")).toBe(
      '{"id":1,"role":"user","content":"hello"}\n',
    );

    const second = await handlers["code.archive_segment"]({
      workspace: repo,
      lines: ['{"id":2,"role":"assistant","content":"hi"}'],
    });
    expect(second.path).toBe(".atlas-code/transcripts/segment-002.jsonl");

    const blocked = makeRunner((real) => real === repo);
    await expect(
      blocked.handlers["code.archive_segment"]({
        workspace: repo,
        lines: ['{"id":3}'],
      }),
    ).rejects.toMatchObject({ code: "off_limits" });
  });

  it("creates and finalizes isolated task worktrees (cleans unchanged, keeps modified)", async () => {
    const { handlers } = makeRunner();

    const wtClean = await handlers["code.worktree_create"]({
      workspace: repo,
      description: "Inspect module",
      token: "abcdef123456",
    });
    expect(wtClean.parent_workspace).toBe(repo);
    expect(wtClean.branch).toMatch(/^atlas\/task-inspect-module-abcdef12$/);
    expect(existsSync(wtClean.worktree_path)).toBe(true);

    const finalizedClean = await handlers["code.worktree_finalize"]({
      parent_workspace: wtClean.parent_workspace,
      worktree_path: wtClean.worktree_path,
      branch: wtClean.branch,
      base_head: wtClean.base_head,
    });
    expect(finalizedClean.changed).toBe(false);
    expect(finalizedClean.cleaned).toBe(true);
    expect(existsSync(wtClean.worktree_path)).toBe(false);

    const wtDirty = await handlers["code.worktree_create"]({
      workspace: repo,
      description: "Fix parser",
      token: "998877665544",
    });
    writeFileSync(join(wtDirty.worktree_path, "app.ts"), "export const value = 42;\n", "utf8");
    const finalizedDirty = await handlers["code.worktree_finalize"]({
      parent_workspace: wtDirty.parent_workspace,
      worktree_path: wtDirty.worktree_path,
      branch: wtDirty.branch,
      base_head: wtDirty.base_head,
    });
    expect(finalizedDirty.changed).toBe(true);
    expect(finalizedDirty.cleaned).toBe(false);
    expect(finalizedDirty.summary).toContain("app.ts");
    expect(existsSync(wtDirty.worktree_path)).toBe(true);
    // Parent workspace remained untouched.
    expect(readFileSync(join(repo, "app.ts"), "utf8")).toBe("export const value = 1;\n");

    await expect(
      handlers["code.worktree_create"]({
        workspace: nonGit,
        description: "Fail outside git",
        token: "11223344",
      }),
    ).rejects.toMatchObject({ code: "bad_request" });
  });

  it("preserves the worktree and branch when git status fails during finalize", async () => {
    const { handlers } = makeRunner();

    const wt = await handlers["code.worktree_create"]({
      workspace: repo,
      description: "Corrupt index",
      token: "deadbeef1234",
    });
    writeFileSync(join(wt.worktree_path, "app.ts"), "export const value = 777;\n", "utf8");
    const gitdirLine = readFileSync(join(wt.worktree_path, ".git"), "utf8").trim();
    const gitdir = gitdirLine.replace(/^gitdir:\s*/, "");
    writeFileSync(join(gitdir, "index"), "corrupt-index-bytes", "utf8");

    const finalized = await handlers["code.worktree_finalize"]({
      parent_workspace: wt.parent_workspace,
      worktree_path: wt.worktree_path,
      branch: wt.branch,
      base_head: wt.base_head,
    });

    expect(finalized.changed).toBe(true);
    expect(finalized.cleaned).toBe(false);
    expect(finalized.summary).toContain("Could not verify worktree status");
    expect(existsSync(wt.worktree_path)).toBe(true);
    expect(readFileSync(join(wt.worktree_path, "app.ts"), "utf8")).toBe(
      "export const value = 777;\n",
    );
    expect(git(repo, ["rev-parse", "--verify", `refs/heads/${wt.branch}`])).toBe(wt.base_head);
  });

  it("reports cleaned false and keeps the branch when worktree remove fails", async () => {
    const { handlers } = makeRunner();

    const wt = await handlers["code.worktree_create"]({
      workspace: repo,
      description: "Locked worktree",
      token: "cafebabe5678",
    });
    git(repo, ["worktree", "lock", wt.worktree_path]);

    const finalized = await handlers["code.worktree_finalize"]({
      parent_workspace: wt.parent_workspace,
      worktree_path: wt.worktree_path,
      branch: wt.branch,
      base_head: wt.base_head,
    });

    expect(finalized.cleaned).toBe(false);
    expect(existsSync(wt.worktree_path)).toBe(true);
    expect(git(repo, ["rev-parse", "--verify", `refs/heads/${wt.branch}`])).toBe(wt.base_head);
  });
});
