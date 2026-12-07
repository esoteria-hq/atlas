// A coding job's folder on this Mac cleared away.
import { execFile } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { clearDoneSideCopies } from "../../src/main/coding-jobs/clear-away";
import type { Kept } from "../../src/main/coding-jobs/turn";
import { DeviceRefused } from "../../src/main/device/asks";
import {
  BRANCH,
  git,
  IN_PROJECT,
  JOB,
  testComputer,
  outside,
  PROJECT,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

async function finished(mode: string, project: "github" | "other" | "none") {
  const made = testComputer(mode, { project });
  await made.runner.handlers["coding.start"](IN_PROJECT);
  await until(() => made.ended.length === 1);
  const folder = join(made.home, "Atlas", "coding-jobs", JOB);
  return {
    ...made,
    project: join(made.home, PROJECT),
    folder,
    side: join(folder, "repo"),
    restarted: () => made.reopen().clearAway(),
  };
}

function worktrees(project: string): string[] {
  return git(project, "worktree", "list", "--porcelain")
    .split("\n")
    .filter((line) => line.startsWith("worktree "));
}

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a finished Project folder job's side copy when Atlas starts",
  { timeout: 30_000 },
  () => {
    it("goes once its Work branch is merged into the project, the branch and the job's record staying", async () => {
      const { project, folder, side, temps, restarted } = await finished("commit", "none");
      git(project, "merge", "--quiet", "--ff-only", BRANCH);

      await restarted();

      expect(existsSync(side)).toBe(false);
      expect(existsSync(join(temps, "atlas-0123456789ab"))).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
      expect(git(project, "rev-parse", "--verify", BRANCH)).toBe(git(project, "rev-parse", "main"));
      expect(existsSync(join(folder, "job.json"))).toBe(true);
      expect(existsSync(join(folder, "transcript.jsonl"))).toBe(true);
      // Nothing holds the branch now: the user can delete it.
      git(project, "branch", "-d", BRANCH);
    });

    it("goes once its Work branch is merged, though the job locked its side copy", async () => {
      const { project, side, restarted } = await finished("commit", "none");
      git(side, "worktree", "lock", "--reason", "the job's own", side);
      git(project, "merge", "--quiet", "--ff-only", BRANCH);

      await restarted();

      expect(existsSync(side)).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
      git(project, "branch", "-d", BRANCH);
    });

    it("never takes the lock off the user's own worktree that git named as it named the side copy", async () => {
      const { home, project, folder, restarted } = await finished("commit", "none");
      git(project, "merge", "--quiet", "--ff-only", BRANCH);
      await restarted();
      const theirs = join(home, "drive", "repo");
      git(project, "worktree", "add", "--quiet", "-b", "theirs", theirs);
      git(project, "worktree", "lock", "--reason", "on a drive", theirs);

      await restarted();

      expect(git(project, "worktree", "list", "--porcelain")).toContain("locked on a drive");
      const kept = JSON.parse(readFileSync(join(folder, "job.json"), "utf8")) as {
        project: { admin: string | null };
      };
      expect(kept.project.admin).toBeNull();
    });

    it("never takes the lock off the user's own worktree that took the name of a side copy they removed", async () => {
      const { home, project, side, restarted } = await finished("commit", "none");
      rmSync(side, { recursive: true, force: true });
      git(project, "worktree", "prune");
      const theirs = join(home, "drive", "repo");
      git(project, "worktree", "add", "--quiet", "-b", "theirs", theirs);
      git(project, "worktree", "lock", "--reason", "on a drive", theirs);
      git(project, "merge", "--quiet", "--ff-only", BRANCH);

      await restarted();

      expect(git(project, "worktree", "list", "--porcelain")).toContain("locked on a drive");
    });

    it("is made again from the Work branch by a follow-up, its card's transcript read meanwhile", async () => {
      const { project, side, reopen, ended } = await finished("commit", "none");
      git(project, "merge", "--quiet", "--ff-only", BRANCH);
      const again = reopen();
      await again.clearAway();
      expect(existsSync(side)).toBe(false);

      const read = await again.handlers["coding.transcript"]({ job_id: JOB });
      await again.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Fix mobile too",
        mode: "queue",
      });
      await until(() => ended.length === 2);

      expect(read.job_id).toBe(JOB);
      expect(ended[1]).toMatchObject({ state: "done" });
      expect(git(side, "rev-parse", "--abbrev-ref", "HEAD")).toBe(BRANCH);
      expect(git(project, "log", "--format=%s", `main..${BRANCH}`)).toBe("Fix the login loop");
    });

    it.each(["MERGED", "CLOSED"])(
      "goes once its pull request is %s, though a squash left the branch unmerged",
      async (state) => {
        const { project, scratch, side, ended, restarted } = await finished("commit", "github");
        expect(ended[0]?.pr_url).toBe("https://github.com/acme/site/pull/7");
        git(project, "merge", "--quiet", "--squash", BRANCH);
        git(project, "commit", "--quiet", "-m", "Fix the login loop (#7)");
        writeFileSync(join(scratch, "pr-state"), `${state}\n`);

        await restarted();

        expect(existsSync(side)).toBe(false);
        expect(worktrees(project)).toHaveLength(1);
        expect(git(project, "rev-parse", "--verify", BRANCH)).toBe(ended[0]?.commits?.[0]?.sha);
      },
    );

    it("stays while its pull request is open", async () => {
      const { project, scratch, side, restarted } = await finished("commit", "github");
      writeFileSync(join(scratch, "pr-state"), "OPEN\n");

      await restarted();

      expect(existsSync(join(side, "fixed.txt"))).toBe(true);
      expect(worktrees(project)).toHaveLength(2);
    });

    it("goes once its Work branch is gone from the project", async () => {
      const { project, side, restarted } = await finished("commit", "none");
      git(project, "update-ref", "-d", `refs/heads/${BRANCH}`);

      await restarted();

      expect(existsSync(side)).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
    });

    it("goes once the branch it pushed is gone from the project's origin", async () => {
      const { project, github, side, restarted } = await finished("commit", "other");
      git(github, "branch", "--quiet", "-D", BRANCH);

      await restarted();

      expect(existsSync(side)).toBe(false);
      expect(git(project, "rev-parse", "--verify", BRANCH)).toBeTruthy();
    });

    it("stays while its Work branch is unmerged and still there, in the project and on its origin", async () => {
      const { project, side, restarted } = await finished("commit", "other");

      await restarted();

      expect(existsSync(join(side, "fixed.txt"))).toBe(true);
      expect(worktrees(project)).toHaveLength(2);
    });

    it("follows the branch its job renamed its Work branch to: kept while that is unmerged, gone once it is merged", async () => {
      const { project, side, restarted } = await finished("branch-renamed", "none");

      await restarted();
      expect(existsSync(join(side, "fixed.txt"))).toBe(true);

      git(project, "merge", "--quiet", "--ff-only", "feature/renamed");
      await restarted();
      expect(existsSync(side)).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
      expect(git(project, "rev-parse", "--verify", "feature/renamed")).toBe(
        git(project, "rev-parse", "main"),
      );
    });

    it("is made again by a follow-up on the branch its job ended on", async () => {
      const { project, side, reopen, ended } = await finished("branch-renamed", "none");
      git(project, "merge", "--quiet", "--ff-only", "feature/renamed");
      const again = reopen();
      await again.clearAway();
      expect(existsSync(side)).toBe(false);

      await again.handlers["coding.reply"]({
        job_id: JOB,
        prompt: "Fix mobile too",
        mode: "queue",
      });
      await until(() => ended.length === 2);

      expect(ended[1]).toMatchObject({ state: "done", branch: "feature/renamed" });
      expect(git(side, "rev-parse", "--abbrev-ref", "HEAD")).toBe("feature/renamed");
      expect(git(project, "log", "--format=%s", "main..feature/renamed")).toBe(
        "Fix the login loop",
      );
    });

    it("goes when the job committed nothing, what it left uncommitted with it", async () => {
      const { project, side, restarted } = await finished("leftover", "none");
      expect(existsSync(join(side, "half-done.txt"))).toBe(true);

      await restarted();

      expect(existsSync(side)).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
    });

    it("stays while the job works", async () => {
      const { home, scratch, runner } = testComputer("sleep", { project: "none" });
      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => existsSync(join(scratch, "child.pid")));

      await runner.clearAway();

      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB, "repo", ".git"))).toBe(true);
      expect(worktrees(join(home, PROJECT))).toHaveLength(2);
    });

    it("stays when a follow-up starts the job while its branch is being judged", async () => {
      const { home, project, side } = await finished("commit", "none");
      git(project, "merge", "--quiet", "--ff-only", BRANCH);
      const jobs = join(home, "Atlas", "coding-jobs");
      const record = (jobId: string) => join(jobs, jobId, "job.json");
      let followedUp = false;

      await clearDoneSideCopies({
        jobs,
        read: (jobId) => JSON.parse(readFileSync(record(jobId), "utf8")) as Kept,
        keep: (kept) => writeFileSync(record(kept.job_id), JSON.stringify(kept)),
        working: () => followedUp,
        run: (command, cwd) => {
          followedUp = true;
          return new Promise((resolve) => {
            execFile("/bin/sh", ["-c", command], { cwd }, (error, stdout, stderr) =>
              resolve({ code: error ? Number(error.code ?? 1) : 0, output: stdout + stderr }),
            );
          });
        },
        temp: (jobId) => join(home, "temp", jobId),
      });

      expect(existsSync(join(side, "fixed.txt"))).toBe(true);
      expect(worktrees(project)).toHaveLength(2);
    });

    it("judges the branch the project holds, never one the job pointed its side copy at", async () => {
      const { project, side, restarted } = await finished("gitfile", "none");

      await restarted();

      expect(existsSync(join(side, "fixed.txt"))).toBe(true);
      expect(worktrees(project)).toHaveLength(2);
    });

    it("keeps a side copy whose origin can't be reached, and clears it away a later time", async () => {
      const { project, github, side, restarted } = await finished("commit", "other");
      git(github, "branch", "--quiet", "-D", BRANCH);
      git(project, "remote", "set-url", "origin", join(github, "..", "gone.git"));

      await restarted();
      expect(existsSync(join(side, "fixed.txt"))).toBe(true);

      git(project, "remote", "set-url", "origin", github);
      await restarted();
      expect(existsSync(side)).toBe(false);
    });
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a coding job deleted on this Mac (coding.remove)",
  { timeout: 30_000 },
  () => {
    it("removes its folder, its temporary folder and its side copy, the project's git told so, its Work branch staying", async () => {
      const { project, folder, temps, runner, ended } = await finished("commit", "none");
      expect(existsSync(join(temps, "atlas-0123456789ab"))).toBe(true);

      const removed = await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(removed).toEqual({ job_id: JOB, removed: true });
      expect(existsSync(folder)).toBe(false);
      expect(existsSync(join(temps, "atlas-0123456789ab"))).toBe(false);
      expect(worktrees(project)).toHaveLength(1);
      expect(git(project, "rev-parse", "--verify", BRANCH)).toBe(ended[0]?.commits?.[0]?.sha);
      git(project, "branch", "--quiet", "-D", BRANCH);
    });

    it("removes a side copy the job locked, the project's git told so", async () => {
      const { project, side, runner } = await finished("commit", "none");
      git(side, "worktree", "lock", side);

      await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(worktrees(project)).toHaveLength(1);
      git(project, "branch", "--quiet", "-D", BRANCH);
    });

    it("is already done for a job it removed before", async () => {
      const { runner } = await finished("commit", "none");
      await runner.handlers["coding.remove"]({ job_id: JOB });

      const again = await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(again).toEqual({ job_id: JOB, removed: false });
    });

    it("removes a cloned Repository's job folder and its temporary folder", async () => {
      const { home, temps, runner, ended } = testComputer();
      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
      expect(existsSync(join(temps, "atlas-0123456789ab"))).toBe(false);
    });

    it("stops a job still working first", async () => {
      const { home, scratch, runner, ended } = testComputer("sleep", { project: "none" });
      await runner.handlers["coding.start"](IN_PROJECT);
      await until(() => existsSync(join(scratch, "child.pid")));

      await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(runner.busy()).toBe(false);
      expect(ended[0]).toMatchObject({ job_id: JOB, state: "stopped" });
      expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
      expect(worktrees(join(home, PROJECT))).toHaveLength(1);
    });

    it("never follows a link the job planted in its folder", async () => {
      const kept = join(outside, "kept");
      mkdirSync(kept, { recursive: true });
      writeFileSync(join(kept, "the-users.txt"), "keep me\n");
      const { folder, runner } = await finished("links", "none");

      await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(existsSync(folder)).toBe(false);
      expect(readFileSync(join(kept, "the-users.txt"), "utf8")).toBe("keep me\n");
    });

    it("tells the project's own git, never the one the job pointed its side copy at", async () => {
      const { project, runner } = await finished("gitfile", "none");

      await runner.handlers["coding.remove"]({ job_id: JOB });

      expect(worktrees(project)).toHaveLength(1);
      git(project, "branch", "--quiet", "-D", BRANCH);
    });

    it("refuses a job id that isn't one", async () => {
      const { runner } = testComputer();

      const refused = await runner.handlers["coding.remove"]({ job_id: ".." }).catch(
        (error: unknown) => error,
      );

      expect(refused).toBeInstanceOf(DeviceRefused);
    });
  },
);
