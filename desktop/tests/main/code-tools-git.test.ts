// Tests for Atlas Code's git workspace handlers (`code.git_status`, `code.git_diff`,
// `code.git_worktrees`, `code.git_action`) on real temporary git repositories.
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import {
  type CodeToolHandlers,
  localCodeTools,
  type LocalCodeTools,
} from "../../src/main/code-tools";
import { DeviceRefused } from "../../src/main/device/asks";

let sandboxRoot = "";
let workspace = "";
let outsideDir = "";
const runners: LocalCodeTools[] = [];

beforeEach(() => {
  sandboxRoot = realpathSync(mkdtempSync(join(tmpdir(), "atlas-code-git-")));
  workspace = join(sandboxRoot, "workspace");
  outsideDir = join(sandboxRoot, "outside");
  mkdirSync(workspace, { recursive: true });
  mkdirSync(outsideDir, { recursive: true });
});

afterEach(() => {
  for (const runner of runners.splice(0)) runner.stopAll();
  rmSync(sandboxRoot, { recursive: true, force: true });
});

describe("code.git_status, code.git_diff, code.git_worktrees, and code.git_action", () => {
  const gitEnv = {
    ...process.env,
    GIT_AUTHOR_NAME: "Test",
    GIT_AUTHOR_EMAIL: "test@example.com",
    GIT_COMMITTER_NAME: "Test",
    GIT_COMMITTER_EMAIL: "test@example.com",
  };
  const git = (...args: string[]): string =>
    execFileSync("git", args, { cwd: workspace, env: gitEnv, encoding: "utf8" }).trim();

  function makeGitRunner(): CodeToolHandlers {
    const runner = localCodeTools({
      home: sandboxRoot,
      env: gitEnv,
      shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
      boxShell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
    });
    runners.push(runner);
    return runner.handlers;
  }

  beforeEach(() => {
    writeFileSync(join(workspace, "app.py"), "one\ntwo\nthree\n");
    writeFileSync(join(workspace, "README.md"), "# Project\n");
    git("init", "-q", "-b", "main");
    git("config", "core.autocrlf", "false");
    git("add", "-A");
    git("commit", "-q", "-m", "initial");
  });

  it("reports branch, head, and each change with line counts", async () => {
    writeFileSync(join(workspace, "app.py"), "one\nTWO\nthree\nfour\n");
    writeFileSync(join(workspace, "staged.txt"), "a\nb\n");
    git("add", "staged.txt");
    writeFileSync(join(workspace, "new.txt"), "x\ny\nz\n");

    const status = await makeGitRunner()["code.git_status"]({ workspace });

    expect(status.root).toBe(workspace);
    expect(status.branch).toBe("main");
    expect(status.head).toBe(git("rev-parse", "HEAD"));
    expect(status.dirty).toBe(true);
    const byPath = new Map((status.files ?? []).map((file) => [file.path, file]));
    expect(byPath.get("app.py")).toEqual({
      path: "app.py",
      status: "M",
      staged: false,
      unstaged: true,
      untracked: false,
      added: 2,
      removed: 1,
    });
    expect(byPath.get("staged.txt")).toMatchObject({ staged: true, added: 2 });
    expect(byPath.get("new.txt")).toMatchObject({ status: "??", untracked: true, added: 3 });
  });

  it("refuses a workspace that isn't a git repository", async () => {
    await expect(
      makeGitRunner()["code.git_status"]({ workspace: outsideDir }),
    ).rejects.toBeInstanceOf(DeviceRefused);
  });

  it("diffs the whole workspace, one file, staged changes, and untracked files", async () => {
    writeFileSync(join(workspace, "app.py"), "one\nTWO\nthree\n");
    writeFileSync(join(workspace, "README.md"), "# Project\n\nMore.\n");
    git("add", "README.md");
    writeFileSync(join(workspace, "fresh.txt"), "hello\n");
    const handlers = makeGitRunner();

    const whole = await handlers["code.git_diff"]({ workspace });
    expect(whole.diff).toContain("app.py");
    expect(whole.diff).not.toContain("README.md");
    expect([whole.added, whole.removed, whole.truncated]).toEqual([1, 1, false]);

    const staged = await handlers["code.git_diff"]({ workspace, staged: true });
    expect(staged.diff).toContain("README.md");
    expect([staged.added, staged.removed]).toEqual([2, 0]);

    const one = await handlers["code.git_diff"]({ workspace, path: "app.py" });
    expect(one.diff).toContain("+TWO");

    const untracked = await handlers["code.git_diff"]({ workspace, path: "fresh.txt" });
    expect(untracked.diff).toContain("+hello");
    expect(untracked.added).toBe(1);
  });

  it("refuses a diff path outside the workspace and bounds a large diff", async () => {
    const handlers = makeGitRunner();
    await expect(
      handlers["code.git_diff"]({ workspace, path: "../outside/x.txt" }),
    ).rejects.toBeInstanceOf(DeviceRefused);

    const lines = Array.from({ length: 6000 }, (_, n) => `line ${n} ${"x".repeat(40)}\n`);
    writeFileSync(join(workspace, "app.py"), lines.join(""));
    const bounded = await handlers["code.git_diff"]({ workspace });
    expect(bounded.truncated).toBe(true);
    expect(bounded.diff.length).toBe(200_000);
    expect(bounded.added).toBe(6000);
  });

  it("lists worktrees and local branches", async () => {
    git("branch", "feature/a");
    git("worktree", "add", "-q", join(sandboxRoot, "other-tree"), "-b", "feature/b");

    const listed = await makeGitRunner()["code.git_worktrees"]({ workspace });

    expect(listed.worktrees?.map((tree) => [tree.branch, tree.is_main])).toEqual([
      ["main", true],
      ["feature/b", false],
    ]);
    expect(listed.branches).toEqual(["feature/a", "feature/b", "main"]);
  });

  it("stages, unstages, reverts, and commits", async () => {
    writeFileSync(join(workspace, "app.py"), "changed\n");
    writeFileSync(join(workspace, "README.md"), "# Changed\n");
    const act = makeGitRunner()["code.git_action"];

    expect((await act({ workspace, action: "stage", paths: ["app.py"] })).ok).toBe(true);
    expect(git("diff", "--cached", "--name-only")).toBe("app.py");
    expect((await act({ workspace, action: "unstage", paths: ["app.py"] })).ok).toBe(true);
    expect(git("diff", "--cached", "--name-only")).toBe("");

    await expect(act({ workspace, action: "revert" })).rejects.toThrow(/Name the files/);
    expect((await act({ workspace, action: "revert", paths: ["README.md"] })).ok).toBe(true);
    expect(readFileSync(join(workspace, "README.md"), "utf8")).toBe("# Project\n");

    await expect(act({ workspace, action: "commit", message: " " })).rejects.toThrow(/message/);
    await act({ workspace, action: "stage" });
    const committed = await act({ workspace, action: "commit", message: "Change app" });
    expect(committed.ok).toBe(true);
    expect(committed.commit_sha).toBe(git("rev-parse", "HEAD"));
    expect(git("log", "-1", "--format=%s")).toBe("Change app");

    const nothing = await act({ workspace, action: "commit", message: "Again" });
    expect(nothing.ok).toBe(false);
    expect(nothing.summary).not.toBe("");
  });

  it("creates and checks out branches, refusing invalid names", async () => {
    const act = makeGitRunner()["code.git_action"];

    const created = await act({ workspace, action: "create_branch", branch: "feature/new" });
    expect([created.ok, created.branch]).toEqual([true, "feature/new"]);
    expect(git("branch", "--show-current")).toBe("feature/new");

    const back = await act({ workspace, action: "checkout", branch: "main" });
    expect(back.branch).toBe("main");

    for (const bad of ["-D", "has space", "a..b", "@{-1}", ""]) {
      await expect(act({ workspace, action: "checkout", branch: bad })).rejects.toThrow(
        /valid branch name/,
      );
    }
    expect(git("branch", "--show-current")).toBe("main");
  });

  it("creates and removes linked worktrees while refusing to remove the main worktree", async () => {
    const handlers = makeGitRunner();
    const act = handlers["code.git_action"] as unknown as (
      params: Record<string, unknown>,
    ) => Promise<{
      ok: boolean;
      action: string;
      summary: string;
      branch?: string | null;
      worktree_path?: string | null;
    }>;

    const created = await act({
      workspace,
      action: "worktree_create",
      branch: "feature/wt-desktop",
    });
    expect(created.ok).toBe(true);
    expect(created.branch).toBe("feature/wt-desktop");
    expect(created.worktree_path).toBe(join(sandboxRoot, "workspace-feature-wt-desktop"));

    const listed = await handlers["code.git_worktrees"]({ workspace });
    expect(listed.worktrees?.some((tree) => tree.branch === "feature/wt-desktop")).toBe(true);

    await expect(
      act({ workspace, action: "worktree_remove", worktree_path: workspace }),
    ).rejects.toThrow(/main worktree/);

    const removed = await act({
      workspace,
      action: "worktree_remove",
      worktree_path: created.worktree_path,
    });
    expect(removed.ok).toBe(true);
    expect(removed.action).toBe("worktree_remove");
  });

  it("pushes a branch to a local bare remote and refuses force-push or detached HEAD", async () => {
    const bare = join(sandboxRoot, "origin.git");
    mkdirSync(bare, { recursive: true });
    execFileSync("git", ["init", "-q", "--bare"], { cwd: bare, env: gitEnv });
    git("remote", "add", "origin", bare);
    git("checkout", "-q", "-b", "feature/desktop-push");
    writeFileSync(join(workspace, "pushed.txt"), "ok\n");
    git("add", "pushed.txt");
    git("commit", "-q", "-m", "push commit");

    const act = makeGitRunner()["code.git_action"] as unknown as (
      params: Record<string, unknown>,
    ) => Promise<{
      ok: boolean;
      action: string;
      summary: string;
      branch?: string | null;
    }>;

    const pushed = await act({ workspace, action: "push" });
    expect(pushed.ok).toBe(true);
    expect(pushed.branch).toBe("feature/desktop-push");
    const remoteSha = execFileSync("git", ["rev-parse", "refs/heads/feature/desktop-push"], {
      cwd: bare,
      env: gitEnv,
      encoding: "utf8",
    }).trim();
    expect(remoteSha).toBe(git("rev-parse", "HEAD"));

    await expect(act({ workspace, action: "push", branch: "--force" })).rejects.toThrow(
      /Force-push/,
    );

    const headSha = git("rev-parse", "HEAD");
    git("checkout", "-q", headSha);
    await expect(act({ workspace, action: "push" })).rejects.toThrow(/detached HEAD/);
  });
});
