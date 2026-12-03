// A coding job's folder on this Mac removed when the job is deleted (`coding.remove`), a Project
// folder's git told its side copy is gone, so the user can delete the branch, which stays in the
// project
// (.scratch/self-hosted-coding/issues/05-the-side-copy-is-cleared-away.md).
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import {
  BRANCH,
  git,
  IN_PROJECT,
  JOB,
  mac,
  outside,
  PROJECT,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

/** A finished job in a side copy of the user's billing project, its origin as `project` says. */
async function finished(mode: string, project: "github" | "other" | "none") {
  const made = mac(mode, { project });
  await made.runner.handlers["coding.start"](IN_PROJECT);
  await until(() => made.ended.length === 1);
  const folder = join(made.home, "Atlas", "coding-jobs", JOB);
  return {
    ...made,
    project: join(made.home, PROJECT),
    folder,
    side: join(folder, "repo"),
  };
}

/** The project's worktrees, its own checkout first. */
function worktrees(project: string): string[] {
  return git(project, "worktree", "list", "--porcelain")
    .split("\n")
    .filter((line) => line.startsWith("worktree "));
}

describe("a coding job deleted on this Mac (coding.remove)", { timeout: 30_000 }, () => {
  it("removes its folder and its side copy, the project's git told so, its Work branch staying", async () => {
    const { project, folder, runner, ended } = await finished("commit", "none");

    const removed = await runner.handlers["coding.remove"]({ job_id: JOB });

    expect(removed).toEqual({ job_id: JOB, removed: true });
    expect(existsSync(folder)).toBe(false);
    expect(worktrees(project)).toHaveLength(1);
    expect(git(project, "rev-parse", "--verify", BRANCH)).toBe(ended[0]?.commits?.[0]?.sha);
    git(project, "branch", "--quiet", "-D", BRANCH);
  });

  it("is already done for a job it removed before", async () => {
    const { runner } = await finished("commit", "none");
    await runner.handlers["coding.remove"]({ job_id: JOB });

    const again = await runner.handlers["coding.remove"]({ job_id: JOB });

    expect(again).toEqual({ job_id: JOB, removed: false });
  });

  it("removes a cloned Repository's job folder", async () => {
    const { home, runner, ended } = mac();
    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    await runner.handlers["coding.remove"]({ job_id: JOB });

    expect(existsSync(join(home, "Atlas", "coding-jobs", JOB))).toBe(false);
  });

  it("stops a job still working first", async () => {
    const { home, scratch, runner, ended } = mac("sleep", { project: "none" });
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
    const { runner } = mac();

    const refused = await runner.handlers["coding.remove"]({ job_id: ".." }).catch(
      (error: unknown) => error,
    );

    expect(refused).toBeInstanceOf(DeviceRefused);
  });
});
