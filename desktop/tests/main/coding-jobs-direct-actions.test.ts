// Unified SKILL.md discovery/projection, in-place workspace sandbox scoping and execution,
// coding.files, and coding.git_action tests.
import { execFileSync } from "node:child_process";
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { CodingJobOnTheMac } from "../../src/contract/generated";
import { EXCLUDES, jobBoxProfile } from "../../src/main/coding-jobs/box";
import { localCodingJobs, type LocalCodingJobs } from "../../src/main/coding-jobs/jobs";
import { linuxBoxArgs } from "../../src/main/coding-jobs/linux-box";
import type { Look } from "../../src/main/coding-jobs/look";
import { giveSkills } from "../../src/main/coding-jobs/skills";
import { DeviceRefused } from "../../src/main/device/asks";

const cleanups: (() => void)[] = [];
const activeRunners: LocalCodingJobs[] = [];

afterEach(() => {
  for (const runner of activeRunners.splice(0)) runner.stopAll();
  for (const fn of cleanups.splice(0).reverse()) {
    try {
      fn();
    } catch {
      // Ignore temp cleanup errors.
    }
  }
});

function makeTempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  cleanups.push(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function gitIn(cwd: string, ...args: string[]): string {
  return execFileSync("git", args, {
    cwd,
    encoding: "utf8",
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: "Dana",
      GIT_AUTHOR_EMAIL: "dana@example.com",
      GIT_COMMITTER_NAME: "Dana",
      GIT_COMMITTER_EMAIL: "dana@example.com",
    },
  });
}

function initGitRepo(
  dir: string,
  files: Record<string, string> = { "README.md": "hello\n" },
): void {
  mkdirSync(dir, { recursive: true });
  gitIn(dir, "init", "-b", "main");
  gitIn(dir, "config", "user.name", "Dana");
  gitIn(dir, "config", "user.email", "dana@example.com");
  for (const [rel, content] of Object.entries(files)) {
    const full = join(dir, rel);
    mkdirSync(join(full, ".."), { recursive: true });
    writeFileSync(full, content);
  }
  gitIn(dir, "add", "-A");
  gitIn(dir, "commit", "-m", "Initial commit");
}

async function waitFor(check: () => boolean, timeoutMs = 15_000): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  while (!check()) {
    if (Date.now() > deadline) throw new Error("Timed out waiting for condition.");
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
}

describe("Unified SKILL.md discovery and projection", () => {
  it("discovers bundled and personal skills, blocks escaping symlinks, preserves repo-local skills, and keeps git status clean", () => {
    const root = makeTempDir("atlas-skills-");
    const home = join(root, "home");
    const bundled = join(root, "bundled");
    const jobFolder = join(root, "job");
    const repo = join(jobFolder, "repo");
    const outsideSecret = join(root, "outside-secret");

    initGitRepo(repo, {
      "README.md": "repo\n",
      ".agents/skills/local-only/SKILL.md": "# Repo local wins\n",
    });

    mkdirSync(join(bundled, "bundled-skill"), { recursive: true });
    writeFileSync(join(bundled, "bundled-skill", "SKILL.md"), "# Bundled\n");
    mkdirSync(join(bundled, "shared-skill"), { recursive: true });
    writeFileSync(join(bundled, "shared-skill", "SKILL.md"), "# From bundled\n");
    mkdirSync(join(bundled, "local-only"), { recursive: true });
    writeFileSync(join(bundled, "local-only", "SKILL.md"), "# Should NOT overwrite repo local\n");

    mkdirSync(join(home, ".agents", "skills", "agents-personal"), { recursive: true });
    writeFileSync(
      join(home, ".agents", "skills", "agents-personal", "SKILL.md"),
      "# Personal agents\n",
    );
    mkdirSync(join(home, ".atlas", "skills", "shared-skill"), { recursive: true });
    writeFileSync(
      join(home, ".atlas", "skills", "shared-skill", "SKILL.md"),
      "# From atlas personal\n",
    );

    mkdirSync(outsideSecret, { recursive: true });
    writeFileSync(join(outsideSecret, "SKILL.md"), "# Escaped secret\n");
    symlinkSync(outsideSecret, join(home, ".atlas", "skills", "escaped-symlink"));

    const plugin = giveSkills(bundled, jobFolder, "acp", { home, repository: repo });
    expect(plugin).toBe(join(jobFolder, "coding-skills"));

    expect(readFileSync(join(repo, ".agents/skills/bundled-skill/SKILL.md"), "utf8")).toBe(
      "# Bundled\n",
    );
    expect(readFileSync(join(repo, ".agents/skills/agents-personal/SKILL.md"), "utf8")).toBe(
      "# Personal agents\n",
    );
    expect(readFileSync(join(repo, ".agents/skills/shared-skill/SKILL.md"), "utf8")).toBe(
      "# From atlas personal\n",
    );
    expect(readFileSync(join(repo, ".agents/skills/local-only/SKILL.md"), "utf8")).toBe(
      "# Repo local wins\n",
    );
    expect(existsSync(join(repo, ".agents/skills/escaped-symlink"))).toBe(false);

    const excludesFile = join(jobFolder, EXCLUDES);
    const excludesText = readFileSync(excludesFile, "utf8");
    expect(excludesText).toContain("/.agents/skills/bundled-skill/");
    expect(excludesText).toContain("/.agents/skills/agents-personal/");
    expect(excludesText).toContain("/.agents/skills/shared-skill/");
    expect(excludesText).not.toContain("/.agents/skills/local-only/");

    const status = gitIn(repo, "-c", `core.excludesFile=${excludesFile}`, "status", "--porcelain");
    expect(status.trim()).toBe("");
  });
});

describe("Direct workspace, coding.files, and coding.git_action", () => {
  it("scopes macOS and Linux sandboxes to the in-place project folder without worktree deny rules", () => {
    const home = "/Users/dana";
    const direct = "/Users/dana/Code/my-app";
    const folder = `${home}/Atlas/coding-jobs/job-0123456789abcdef`;

    const macProfile = jobBoxProfile({
      folder,
      home,
      accountHome: home,
      atlasFolders: [`${home}/.atlas`],
      programs: [],
      temp: "/private/var/folders/xy/T",
      ownTemp: "/private/tmp/atlas-0123456789ab",
      agent: "acp",
      project: null,
      direct,
    });
    expect(macProfile).toContain(`(subpath "${direct}")`);
    expect(macProfile).not.toContain(`(deny file-write* (subpath "${direct}")`);

    const linuxHome = "/home/dana";
    const linuxDirect = "/home/dana/code/my-app";
    const look: Look = { found: () => null, names: () => [] };
    const args = linuxBoxArgs(
      {
        folder: `${linuxHome}/Atlas/coding-jobs/job-0123456789abcdef`,
        home: linuxHome,
        accountHome: linuxHome,
        atlasFolders: [`${linuxHome}/.atlas`],
        programs: [],
        ownTemp: "/tmp/atlas-0123456789ab",
        agent: "acp",
        project: null,
        direct: linuxDirect,
        path: "/usr/bin",
      },
      look,
    );
    const bindIdx = args.indexOf(linuxDirect);
    expect(bindIdx).toBeGreaterThan(0);
    expect(args[bindIdx - 1]).toBe("--bind");
    expect(args).not.toContain(`${linuxHome}/Atlas/coding-jobs/job-0123456789abcdef/repo`);
  });

  it.runIf(process.platform !== "win32")(
    "runs in-place inside a local Project folder, leaves it intact on remove/clearAway, and supports coding.files and coding.git_action",
    async () => {
      const root = makeTempDir("atlas-direct-e2e-");
      const home = join(root, "home");
      const binDir = join(root, "bin");
      const originBare = join(root, "origin.git");
      const projectDir = join(home, "Projects", "demo");
      const nonGitDir = join(home, "Projects", "plain");
      const secretDir = join(home, "Secret");
      mkdirSync(binDir, { recursive: true });
      mkdirSync(secretDir, { recursive: true });
      writeFileSync(join(secretDir, "creds.txt"), "top-secret");

      initGitRepo(projectDir, {
        "README.md": "demo\n",
        "src/app.ts": "export const x = 1;\n",
        "src/utils/helper.ts": "export const y = 2;\n",
      });
      gitIn(root, "init", "--bare", originBare);
      gitIn(projectDir, "remote", "add", "origin", originBare);
      gitIn(projectDir, "push", "-u", "origin", "main");
      gitIn(projectDir, "checkout", "-b", "feature/direct-test");

      mkdirSync(join(nonGitDir, "nested"), { recursive: true });
      writeFileSync(join(nonGitDir, "alpha.txt"), "a");
      writeFileSync(join(nonGitDir, "nested", "BetaFile.ts"), "b");

      const harnessPath = join(binDir, "direct-acp");
      writeFileSync(
        harnessPath,
        `#!/usr/bin/env python3
import json, sys
from pathlib import Path

def emit(obj):
    print(json.dumps(obj), flush=True)

for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    msg = json.loads(raw)
    m = msg.get("method")
    if m == "initialize":
        emit({"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": 1}})
    elif m == "session/new":
        emit({"jsonrpc": "2.0", "id": msg["id"], "result": {"sessionId": "direct-s-1"}})
    elif m == "session/prompt":
        Path("src/app.ts").write_text("export const x = 42;\\n")
        Path("src/new-direct.ts").write_text("export const created = true;\\n")
        emit({
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": "direct-s-1",
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "Updated directly in project."},
                },
            },
        })
        emit({"jsonrpc": "2.0", "id": msg["id"], "result": {"stopReason": "end_turn"}})
`,
      );
      chmodSync(harnessPath, 0o755);

      const editorMarker = join(root, "editor-opened.txt");
      const fakeZed = join(binDir, "zed");
      writeFileSync(fakeZed, `#!/bin/sh\nprintf '%s' "$1" > ${JSON.stringify(editorMarker)}\n`);
      chmodSync(fakeZed, 0o755);

      const fakeGh = join(binDir, "gh");
      writeFileSync(
        fakeGh,
        `#!/bin/sh
if [ "$1" = "auth" ]; then
  exit 0
fi
if [ "$1" = "pr" ] && [ "$2" = "create" ]; then
  echo "https://github.com/acme/demo/pull/99"
  exit 0
fi
exit 0
`,
      );
      chmodSync(fakeGh, 0o755);

      const openedFolders: string[] = [];
      const ended: CodingJobOnTheMac[] = [];
      const jobs = localCodingJobs({
        home,
        shell: (command) => ({ program: "/bin/sh", args: ["-c", command] }),
        env: { ...process.env, HOME: home, PATH: `${binDir}:/usr/bin:/bin` },
        openCode: async () => "/nonexistent/opencode",
        offLimits: (real) => real.startsWith(secretDir),
        paths: { temps: root },
        host: {
          openFolder: async (f) => {
            openedFolders.push(f);
            return true;
          },
        },
        ended: (job) => ended.push(job),
      });
      activeRunners.push(jobs);

      const jobId = "job-4444444444444444";
      await jobs.handlers["coding.start"]({
        job_id: jobId,
        agent: "acp",
        repo: null,
        folder: "~/Projects/demo",
        workspace_mode: "direct",
        work_branch: "feature/direct-test",
        title: "In-place workspace edit",
        prompt: "Edit src/app.ts directly",
        brief: "",
        harness: { id: "direct-acp", name: "Direct ACP", command: harnessPath },
      });

      await waitFor(() => ended.some((j) => j.job_id === jobId));
      expect(readFileSync(join(projectDir, "src/app.ts"), "utf8")).toBe("export const x = 42;\n");
      expect(existsSync(join(home, "Atlas/coding-jobs", jobId, "repo"))).toBe(false);

      const listedByJob = await jobs.handlers["coding.files"]({
        job_id: jobId,
        query: "SRC/",
        limit: 50,
      });
      expect(listedByJob.files).toContain("src/app.ts");
      expect(listedByJob.files).toContain("src/new-direct.ts");

      const listedByFolder = await jobs.handlers["coding.files"]({
        folder: "~/Projects/plain",
        query: "beta",
        limit: 500,
      });
      expect(listedByFolder.files).toEqual(["nested/BetaFile.ts"]);

      await expect(jobs.handlers["coding.files"]({ folder: "~/Secret" })).rejects.toThrow(
        DeviceRefused,
      );

      const committed = await jobs.handlers["coding.git_action"]({
        job_id: jobId,
        action: "commit",
        message: "Apply in-place edits",
      });
      expect(committed.ok).toBe(true);
      expect(gitIn(projectDir, "log", "-1", "--pretty=%s").trim()).toBe("Apply in-place edits");

      const pushed = await jobs.handlers["coding.git_action"]({
        job_id: jobId,
        action: "push_pr",
      });
      expect(pushed.ok).toBe(true);
      expect(
        gitIn(originBare, "rev-parse", "--verify", "refs/heads/feature/direct-test").trim(),
      ).toBeTruthy();

      const opened = await jobs.handlers["coding.git_action"]({
        job_id: jobId,
        action: "open_editor",
        editor: "zed",
      });
      expect(opened).toEqual({ job_id: jobId, ok: true, detail: "Opened in zed." });
      await waitFor(() => existsSync(editorMarker));
      expect(readFileSync(editorMarker, "utf8")).toBe(projectDir);

      await jobs.clearAway();
      expect(existsSync(join(projectDir, "src/app.ts"))).toBe(true);

      const removed = await jobs.handlers["coding.remove"]({ job_id: jobId });
      expect(removed).toEqual({ job_id: jobId, removed: true });
      expect(existsSync(join(home, "Atlas/coding-jobs", jobId))).toBe(false);
      expect(existsSync(join(projectDir, "src/app.ts"))).toBe(true);
    },
  );
});
