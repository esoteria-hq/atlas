// A coding job on this Mac in one of the user's Project folders: it works in a side copy of the
// project (a git worktree at the job folder's `repo`) on its Work branch, which lands in the
// project itself, never touching the user's checkout, uncommitted work or git settings; at its end
// the branch is pushed from the project's own git folder to its origin, its pull request opened
// when that is GitHub, and with no origin it stays in the project; a folder the job may not work in
// is refused at the start. What the box lets it write of the project's git data is
// coding-jobs-box-project.test.ts'.
import {
  chmodSync,
  existsSync,
  lstatSync,
  mkdirSync,
  readFileSync,
  renameSync,
  rmSync,
  symlinkSync,
  utimesSync,
  writeFileSync,
} from "node:fs";
import { spawn } from "node:child_process";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, onTestFinished } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import {
  BRANCH,
  COMPUTER,
  git,
  gitEnv,
  IN_PROJECT,
  JOB,
  testComputer,
  PNG,
  PROJECT,
  PROJECT_FILES,
  STANDS_IN_FOR_A_MAC,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

/** Whether the tests' git makes a project in git's reftable format, as git 2.45 and later do. */
const MAKES_REFTABLE = (() => {
  const version = /(\d+)\.(\d+)/.exec(git(tmpdir(), "--version"));
  const [major, minor] = [Number(version?.[1] ?? 0), Number(version?.[2] ?? 0)];
  return major > 2 || (major === 2 && minor >= 45);
})();

function whatTheUserHas(project: string) {
  return {
    head: git(project, "rev-parse", "--abbrev-ref", "HEAD"),
    commit: git(project, "rev-parse", "HEAD"),
    status: git(project, "status", "--porcelain"),
    login: readFileSync(join(project, "login.py"), "utf8"),
    notes: readFileSync(join(project, "notes.txt"), "utf8"),
    files: PROJECT_FILES.map((file) => readFileSync(join(project, file), "utf8")),
  };
}

function isLink(path: string): boolean {
  try {
    return lstatSync(path).isSymbolicLink();
  } catch {
    return false;
  }
}

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a coding job in a Project folder on this Mac",
  { timeout: 30_000 },
  () => {
    it("works in a side copy on its Work branch, which lands in the project with the user's checkout untouched", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const project = join(home, PROJECT);
      const before = whatTheUserHas(project);

      const started = await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      const side = join(home, "Atlas", "coding-jobs", JOB, "repo");
      expect(started).toMatchObject({ job_id: JOB, state: "working" });
      expect(git(side, "rev-parse", "--abbrev-ref", "HEAD")).toBe(BRANCH);
      const [end] = ended;
      expect(end).toMatchObject({ state: "done", branch: BRANCH });
      expect(end?.commits?.map((each) => each.subject)).toEqual(["Fix the login loop"]);
      // The branch is the project's own, started from its commit, made by the user's name.
      expect(git(project, "rev-parse", `refs/heads/${BRANCH}`)).toBe(end?.commits?.[0]?.sha);
      expect(git(project, "rev-parse", `${BRANCH}~1`)).toBe(before.commit);
      expect(git(project, "log", "-1", "--format=%an <%ae>", BRANCH)).toBe(
        "Dana <dana@example.com>",
      );
      // The side copy started from what the project committed, never the user's own edits.
      expect(readFileSync(join(side, "login.py"), "utf8")).toBe("redirect()\n");
      expect(existsSync(join(side, "notes.txt"))).toBe(false);
      expect(whatTheUserHas(project)).toEqual(before);
    });

    it("starts from the branch the launch names", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const project = join(home, PROJECT);

      await runner.handlers["coding.start"]({ ...IN_PROJECT, starting_ref: "release" });
      await until(() => ended.length === 1);

      expect(git(project, "rev-parse", `${BRANCH}~1`)).toBe(git(project, "rev-parse", "release"));
      expect(git(project, "rev-parse", "--abbrev-ref", "HEAD")).toBe("main");
    });

    it("leaves what it is handed and saves out of its commits, never writing the project's own ignore list", async () => {
      const { home, runner, ended } = testComputer("shows", { project: "none" });
      const project = join(home, PROJECT);
      const exclude = readFileSync(join(project, ".git", "info", "exclude"), "utf8");

      await runner.handlers["coding.start"]({
        ...IN_PROJECT,
        attachments: [{ name: "mock.png", data: PNG.toString("base64"), image: true }],
      });
      await until(() => ended.length === 1);

      const committed = git(project, "ls-tree", "-r", "--name-only", BRANCH);
      expect(ended[0]?.state).toBe("done");
      expect(committed).toContain("fixed.txt");
      expect(committed).not.toContain("uploads/");
      expect(committed).not.toContain("atlas-artifacts/");
      expect(readFileSync(join(project, ".git", "info", "exclude"), "utf8")).toBe(exclude);
    });

    it("is told again as it stands when started again, with one side copy", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });

      await runner.handlers["coding.start"](IN_PROJECT);
      const again = await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(again.job_id).toBe(JOB);
      const worktrees = git(join(home, PROJECT), "worktree", "list", "--porcelain");
      expect(worktrees.match(/^worktree /gm)).toHaveLength(2);
    });
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a Project folder job's push on this Mac",
  { timeout: 30_000 },
  () => {
    it("pushes the Work branch to a GitHub origin with the user's sign-in and opens its pull request", async () => {
      const { home, scratch, github, runner, ended } = testComputer("commit", {
        project: "github",
      });

      await runner.handlers["coding.start"]({ ...IN_PROJECT, starting_ref: "release" });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({
        state: "done",
        pr_url: "https://github.com/acme/site/pull/7",
        not_pushed: null,
      });
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(
        git(join(home, PROJECT), "rev-parse", BRANCH),
      );
      const gh = readFileSync(join(scratch, "gh.log"), "utf8");
      expect(gh).toContain(
        `pr create --repo acme/site --head ${BRANCH} --base release --title Fix the login loop`,
      );
    });

    it("pushes the branch the project holds, never one the job's side copy was pointed at", async () => {
      const { home, github, runner, ended } = testComputer("gitfile", { project: "github" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      const theirs = git(join(home, PROJECT), "rev-parse", BRANCH);
      expect(ended[0]?.branch).toBe(BRANCH);
      expect(ended[0]?.commits?.map((each) => each.sha)).toEqual([theirs]);
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(theirs);
    });

    it("pushes the branch its side copy ended on, counting the user's own commits that went with it", async () => {
      const { home, github, runner, ended } = testComputer("branch-new", { project: "github" });

      await runner.handlers["coding.start"]({ ...IN_PROJECT, starting_ref: "release" });
      await until(() => ended.length === 1);

      const project = join(home, PROJECT);
      expect(ended[0]).toMatchObject({
        state: "done",
        branch: "feature/x",
        not_pushed: null,
        pr_url: "https://github.com/acme/site/pull/7",
        pushed_users_commits: 1,
      });
      expect(ended[0]?.commits?.map((each) => each.subject)).toEqual(["Fix the login loop"]);
      expect(git(github, "rev-parse", "refs/heads/feature/x")).toBe(
        git(project, "rev-parse", "feature/x"),
      );
      expect(git(project, "rev-parse", "refs/remotes/origin/feature/x")).toBe(
        ended[0]?.commits?.[0]?.sha,
      );
    });

    it("pushes a Work branch the job renamed under its new name", async () => {
      const { home, github, runner, ended } = testComputer("branch-renamed", { project: "github" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({
        state: "done",
        branch: "feature/renamed",
        not_pushed: null,
      });
      expect(git(github, "rev-parse", "refs/heads/feature/renamed")).toBe(
        git(join(home, PROJECT), "rev-parse", "feature/renamed"),
      );
    });

    it("pushes to an origin elsewhere but opens no pull request, saying where the branch is", async () => {
      const { github, scratch, runner, ended } = testComputer("commit", { project: "other" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", pr_url: null });
      expect(ended[0]?.not_pushed).toContain(`Atlas pushed ${BRANCH} to the project's origin`);
      expect(ended[0]?.not_pushed).toContain("as it does at every job's end");
      expect(ended[0]?.not_pushed).toContain("only on GitHub");
      expect(ended[0]?.not_pushed).toContain("billing");
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
      expect(existsSync(join(scratch, "gh.log"))).toBe(false);
    });

    it("pushes nothing for a project with no remote: the branch stays in the project, and the end says so", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", pr_url: null });
      expect(ended[0]?.not_pushed).toBe(
        `The project billing has no remote, so nothing was pushed: ${BRANCH} is in the project on this ${COMPUTER}.`,
      );
      expect(git(join(home, PROJECT), "rev-parse", BRANCH)).toBe(ended[0]?.commits?.[0]?.sha);
    });

    it("says how many of the user's own unpushed commits its first push took to the origin", async () => {
      const { runner, ended } = testComputer("amend-later", { project: "github" });

      await runner.handlers["coding.start"]({ ...IN_PROJECT, starting_ref: "release" });
      await until(() => ended.length === 1);
      await runner.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Also on mobile",
        mode: "queue",
      });
      await until(() => ended.length === 2);

      expect(ended[0]).toMatchObject({ not_pushed: null, pushed_users_commits: 1 });
      // The second push takes nothing of the user's the first didn't.
      expect(ended[1]).toMatchObject({ not_pushed: null, pushed_users_commits: 0 });
    });

    it("leaves the project knowing its origin holds the pushed Work branch, as git push would", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "other" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      const project = join(home, PROJECT);
      const pushed = ended[0]?.commits?.[0]?.sha;
      expect(git(project, "rev-parse", `refs/remotes/origin/${BRANCH}`)).toBe(pushed);
      // A later job's count of the user's unpushed commits leaves out what this push took.
      expect(git(project, "rev-list", "--count", BRANCH, "--not", "--remotes=origin")).toBe("0");
    });

    it("leaves no link or pipe in the project's refs and logs, so neither Atlas's git nor the user's writes or waits on one", async () => {
      const { home, scratch, runner, ended } = testComputer("git-links", { project: "other" });
      const usersOwn = join(scratch, "bashrc");
      writeFileSync(usersOwn, "# the user's own\n");
      const project = join(home, PROJECT);

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      const admin = git(join(home, "Atlas", "coding-jobs", JOB, "repo"), "rev-parse", "--git-dir");
      expect(ended[0]).toMatchObject({ state: "done", pr_url: null });
      expect(readFileSync(usersOwn, "utf8")).toBe("# the user's own\n");
      for (const log of [
        join(project, ".git", "logs", "HEAD"),
        join(project, ".git", "logs", "refs", "remotes", "origin", BRANCH),
        join(admin, "logs", "HEAD"),
      ]) {
        expect(isLink(log), log).toBe(false);
      }
      expect(existsSync(join(project, ".git", "refs", "heads", "stuck"))).toBe(false);
      git(project, "checkout", "--quiet", "release");
      expect(readFileSync(usersOwn, "utf8")).toBe("# the user's own\n");
    });

    it("leaves none of the git locks its job left in the project, so the user's git still packs refs, moves their branches, stashes and writes its commit-graph", async () => {
      const { home, runner, ended } = testComputer("locks", { project: "none" });
      const project = join(home, PROJECT);

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      const admin = git(join(home, "Atlas", "coding-jobs", JOB, "repo"), "rev-parse", "--git-dir");
      expect(ended[0]).toMatchObject({ state: "done" });
      for (const lock of [
        ...[
          "packed-refs.lock",
          "refs/heads/main.lock",
          "refs/heads/release.lock",
          "HEAD.lock",
          "logs/HEAD.lock",
          "logs/refs/heads/main.lock",
          "logs/refs/stash.lock",
          "shallow.lock",
          "objects/maintenance.lock",
          "objects/info/commit-graph.lock",
          "objects/info/commit-graphs/commit-graph-chain.lock",
        ].map((name) => join(project, ".git", name)),
        join(admin, "ORIG_HEAD.lock"),
        join(admin, "logs", "HEAD.lock"),
      ]) {
        expect(existsSync(lock), lock).toBe(false);
      }
      git(project, "commit", "--quiet", "--allow-empty", "-m", "The user's own");
      git(project, "branch", "--quiet", "-f", "release", "main");
      git(project, "pack-refs", "--all");
      git(project, "stash", "push", "--quiet", "--include-untracked");
      git(project, "stash", "drop", "--quiet");
      git(project, "reflog", "expire", "--expire=now", "--all");
      git(project, "commit-graph", "write", "--reachable");
      git(project, "maintenance", "run", "--task=commit-graph");
    });

    it("never removes a ref lock the user's own git holds as the turn ends, and removes the one the job left once nothing works in the project", async () => {
      const { home, scratch, runner, ended } = testComputer("wait-go", { project: "none" });
      const project = join(home, PROJECT);
      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => existsSync(join(scratch, "agent.log")));
      const [held, release] = [join(scratch, "held"), join(scratch, "release")];
      // git holds the branch's lock while this hook runs; the job's own commits run it too.
      writeFileSync(
        join(project, ".git", "hooks", "reference-transaction"),
        `#!/bin/sh\n[ "$1" = prepared ] && [ "$(pwd -P)" = '${project}' ] && touch '${held}' && until [ -e '${release}' ]; do sleep 0.05; done\nexit 0\n`,
        { mode: 0o755 },
      );
      const commit = spawn("git", ["commit", "--quiet", "--allow-empty", "-m", "The user's own"], {
        cwd: project,
        env: gitEnv,
        stdio: "ignore",
      });
      const committed = new Promise<number | null>((done) => commit.on("exit", done));
      await until(() => existsSync(held));
      const left = join(project, ".git", "refs", "heads", "release.lock");
      writeFileSync(left, "");

      writeFileSync(join(scratch, "go"), "");
      await until(() => ended.length === 1);
      await new Promise((done) => setTimeout(done, 500));
      const whileHeld = existsSync(left);
      writeFileSync(release, "");

      expect(ended[0]).toMatchObject({ state: "done" });
      expect(whileHeld, "the job's lock while the user's git works").toBe(true);
      expect(await committed, "the user's commit").toBe(0);
      expect(git(project, "log", "-1", "--format=%s", "main")).toBe("The user's own");
      await until(() => !existsSync(left));
    });

    it("ends its turn as it would when a lock it left can't be removed", async () => {
      const { home, runner, ended } = testComputer("stuck-lock", { project: "none" });
      const team = join(home, PROJECT, ".git", "refs", "heads", "team");
      onTestFinished(() => chmodSync(team, 0o755));

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", error: null });
      expect(ended[0]?.commits?.map((each) => each.subject)).toEqual(["Fix the login loop"]);
    });

    it("keeps a ref lock that was in the project before its job's turn, the user's git's own", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const lock = join(home, PROJECT, ".git", "refs", "heads", "release.lock");
      writeFileSync(lock, "");

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done" });
      expect(existsSync(lock)).toBe(true);
    });

    it("clears what a job cut short by Atlas quitting left in the project's refs and logs as Atlas starts again", async () => {
      const { home, scratch, runner, reopen } = testComputer("sleep", { project: "none" });
      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => existsSync(join(scratch, "child.pid")));
      runner.stopAll();
      const log = join(home, PROJECT, ".git", "logs", "refs", "heads", "release");
      rmSync(log);
      symlinkSync(join(scratch, "bashrc"), log);

      reopen();

      expect(isLink(log)).toBe(false);
    });

    it("removes a ref lock a turn cut short by Atlas quitting left as Atlas starts again, however often, keeping the user's own", async () => {
      const { home, scratch, runner, reopen, ended } = testComputer("sleep", { project: "none" });
      const refs = join(home, PROJECT, ".git", "refs", "heads");
      const usersOwn = join(refs, "release.lock");
      writeFileSync(usersOwn, "");
      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => existsSync(join(scratch, "child.pid")));
      // What's on disk the moment Atlas quits: this runner, unlike a quit app, goes on to end the
      // turn.
      const record = join(home, "Atlas", "coding-jobs", JOB, "job.json");
      const asAtlasQuit = readFileSync(record, "utf8");
      runner.stopAll();
      await until(() => ended.length === 1);
      writeFileSync(record, asAtlasQuit);
      const left = join(refs, "main.lock");
      writeFileSync(left, "");
      const old = new Date(Date.now() - 60_000);
      utimesSync(left, old, old);

      reopen();
      reopen();

      await until(() => !existsSync(left));
      expect(existsSync(usersOwn)).toBe(true);
    });

    it("counts none of the user's commits when the side copy started on what the origin has", async () => {
      const { runner, ended } = testComputer("commit", { project: "github" });

      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ not_pushed: null, pushed_users_commits: 0 });
    });

    it.each(["workflow", "rewrite"])(
      "pushes the Work branch whatever the job did with it (%s)",
      async (mode) => {
        const { home, github, runner, ended } = testComputer(mode, { project: "github" });

        await runner.handlers["coding.start"](IN_PROJECT);
        await until(() => ended.length === 1);

        expect(ended[0]).toMatchObject({
          state: "done",
          not_pushed: null,
          pr_url: "https://github.com/acme/site/pull/7",
        });
        expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(
          git(join(home, PROJECT), "rev-parse", BRANCH),
        );
      },
    );
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a Project folder a coding job may not work in",
  { timeout: 30_000 },
  () => {
    const refusals: [string, (home: string) => Partial<typeof IN_PROJECT>][] = [
      ["a folder outside the home folder", () => ({ folder: "~/../elsewhere" })],
      ["the home folder itself", () => ({ folder: "~/" })],
      ["a folder that isn't there", () => ({ folder: "~/code/gone" })],
      ["a folder with no git", (home) => made(home, "code/plain", "plain")],
      ["a project with no commit yet", (home) => made(home, "code/empty", "empty")],
      ["Atlas's own folder", (home) => made(home, ".atlas/project", "project")],
      [
        "a coding job's folder",
        (home) => made(home, "Atlas/coding-jobs/job-other/repo", "project"),
      ],
      ["a branch the project hasn't", () => ({ starting_ref: "nope" })],
    ];

    it.each(refusals)("refuses %s at the start, making nothing", async (_, given) => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const asked = { ...IN_PROJECT, ...given(home) };

      const refused = await runner.handlers["coding.start"](asked).catch((error: unknown) => error);

      expect(refused).toBeInstanceOf(DeviceRefused);
      expect(refused instanceof DeviceRefused && refused.code).toBe("failed");
      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
      expect(git(join(home, PROJECT), "branch", "--list", BRANCH)).toBe("");
      expect(ended).toEqual([]);
    });

    it.runIf(MAKES_REFTABLE)(
      "refuses a project whose git keeps its branches in reftable, saying why",
      async () => {
        const { home, runner, ended } = testComputer("commit", { project: "none" });
        const asked = { ...IN_PROJECT, ...made(home, "code/tables", "reftable") };

        const refused = await runner.handlers["coding.start"](asked).catch(
          (error: unknown) => error,
        );

        expect(refused).toBeInstanceOf(DeviceRefused);
        expect(refused instanceof DeviceRefused && refused.message).toBe(
          "~/code/tables keeps its branches in git's reftable format, where Atlas can't keep a coding job from moving the branches the user has checked out, so nothing started.",
        );
        expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
        expect(git(join(home, "code", "tables"), "worktree", "list")).not.toContain("\n");
        expect(ended).toEqual([]);
      },
    );

    it.each([
      ["as git writes it", "[extensions]\n\trefStorage = reftable\n"],
      ["on the section's line", '[Extensions] refstorage = "reftable" # tables\n'],
    ])(
      "refuses a project whose config names reftable (%s) in the same words whatever git it has",
      async (_, extensions) => {
        const { home, runner, ended } = testComputer("commit", { project: "none" });
        const asked = { ...IN_PROJECT, ...made(home, "code/tables", "project") };
        claimsFormatOne(join(home, "code", "tables"), extensions);

        const refused = await runner.handlers["coding.start"](asked).catch(
          (error: unknown) => error,
        );

        expect(refused instanceof DeviceRefused && refused.message).toBe(
          "~/code/tables keeps its branches in git's reftable format, where Atlas can't keep a coding job from moving the branches the user has checked out, so nothing started.",
        );
        expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
        expect(ended).toEqual([]);
      },
    );

    it.each([
      [
        "its .git a link to a git folder elsewhere",
        (home: string, folder: string) => {
          const elsewhere = join(home, "kept", "tables.git");
          mkdirSync(join(home, "kept"));
          renameSync(join(folder, ".git"), elsewhere);
          symlinkSync(elsewhere, join(folder, ".git"));
        },
      ],
      [
        "its config a link to a file elsewhere",
        (home: string, folder: string) => {
          const elsewhere = join(home, "kept-config");
          renameSync(join(folder, ".git", "config"), elsewhere);
          symlinkSync(elsewhere, join(folder, ".git", "config"));
        },
      ],
    ])("refuses a project whose config names reftable, %s, in the same words", async (_, link) => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const folder = join(home, "code", "tables");
      const asked = { ...IN_PROJECT, ...made(home, "code/tables", "project") };
      claimsFormatOne(folder, "[extensions]\n\trefStorage = reftable\n");
      link(home, folder);

      const refused = await runner.handlers["coding.start"](asked).catch((error: unknown) => error);

      expect(refused instanceof DeviceRefused && refused.message).toBe(
        "~/code/tables keeps its branches in git's reftable format, where Atlas can't keep a coding job from moving the branches the user has checked out, so nothing started.",
      );
      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
      expect(ended).toEqual([]);
    });

    it("refuses a project whose git settings it can't read, saying so", async () => {
      const { home, runner, ended } = testComputer("commit", { project: "none" });
      const folder = join(home, "code", "hidden");
      const asked = { ...IN_PROJECT, ...made(home, "code/hidden", "project") };
      rmSync(join(folder, ".git", "config"));
      symlinkSync(join(home, "nowhere"), join(folder, ".git", "config"));

      const refused = await runner.handlers["coding.start"](asked).catch((error: unknown) => error);

      expect(refused instanceof DeviceRefused && refused.message).toBe(
        "~/code/hidden keeps git settings Atlas can't read, so nothing started.",
      );
      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
      expect(ended).toEqual([]);
    });

    it("refuses a project git can't read with git's whole reason on one line", async () => {
      const { home, runner } = testComputer("commit", { project: "none" });
      const asked = { ...IN_PROJECT, ...made(home, "code/odd", "project") };
      claimsFormatOne(join(home, "code", "odd"), "[extensions]\n\tnoSuchThing = yes\n");

      const refused = await runner.handlers["coding.start"](asked).catch((error: unknown) => error);

      expect(refused instanceof DeviceRefused && refused.message).toMatch(
        /^~\/code\/odd isn't a project git can read: fatal: [^\n\t]*nosuchthing[^\n\t]*, so nothing started\.$/,
      );
    });
  },
);

/** Gives a project's config git's repository format 1 and the extensions named. */
function claimsFormatOne(folder: string, extensions: string) {
  const config = join(folder, ".git", "config");
  const said = readFileSync(config, "utf8");
  writeFileSync(
    config,
    said.replace("repositoryformatversion = 0", "repositoryformatversion = 1") + extensions,
  );
}

function made(
  home: string,
  path: string,
  what: "plain" | "empty" | "project" | "reftable",
): Partial<typeof IN_PROJECT> {
  const folder = join(home, path);
  mkdirSync(folder, { recursive: true });
  writeFileSync(join(folder, "README.md"), "a folder\n");
  if (what !== "plain") {
    git(folder, "init", "--quiet", ...(what === "reftable" ? ["--ref-format=reftable"] : []));
  }
  if (what === "project" || what === "reftable") {
    git(folder, "add", "README.md");
    git(folder, "commit", "--quiet", "-m", "Start");
  }
  return { folder: `~/${path}` };
}
