// How a coding job on this Mac reaches GitHub: its coding agent sees none of the user's git or
// GitHub sign-ins, and the desktop pushes the Work branch alone with them, from a copy of its own,
// whatever the branch changes (.github/ too) and however the job rewrote it, but never over a
// push that wasn't Atlas's own (--force-with-lease), and opens its pull request with the user's
// gh (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md,
// docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { BRANCH, boxed, git, JOB, mac, START, stopRunners, until } from "./coding-jobs-mac";

afterEach(stopRunners);

describe("a coding job's push on this Mac", { timeout: 30_000 }, () => {
  it.each(["workflow", "codeowners"])(
    "pushes a Work branch that changes .github/ (%s)",
    async (mode) => {
      const { github, runner, ended } = mac(mode);

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", not_pushed: null });
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    },
  );

  it("pushes a Work branch whose job rewrote the commit it started from", async () => {
    const { home, github, runner, ended } = mac("rewrite");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
    expect(ended[0]).toMatchObject({ state: "done", not_pushed: null });
    expect(git(github, "log", "-1", "--format=%s", `refs/heads/${BRANCH}`)).toBe(
      "Start, rewritten",
    );
    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(
      git(repository, "rev-parse", BRANCH),
    );
  });

  it("pushes again over its own earlier push once a follow-up rewrote the branch", async () => {
    const { github, runner, ended } = mac("amend-later");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);
    const first = git(github, "rev-parse", `refs/heads/${BRANCH}`);
    await runner.handlers["coding.reply"]({ job_id: JOB, prompt: "Also on mobile" });
    await until(() => ended.length === 2);

    expect(ended[1]).toMatchObject({ state: "done", not_pushed: null });
    const second = git(github, "rev-parse", `refs/heads/${BRANCH}`);
    expect(second).not.toBe(first);
    expect(git(github, "log", "-1", "--format=%s", second)).toBe("Fix the login loop, amended");
  });

  it("doesn't overwrite what someone else pushed to the Work branch since Atlas last pushed it", async () => {
    const { scratch, github, runner, ended } = mac("amend-later");
    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);
    const theirs = join(scratch, "theirs");
    git(scratch, "clone", "--quiet", "--branch", BRANCH, github, theirs);
    git(theirs, "commit", "--quiet", "--allow-empty", "-m", "A reviewer's fix");
    git(theirs, "push", "--quiet", "origin", BRANCH);
    const reviewed = git(github, "rev-parse", `refs/heads/${BRANCH}`);

    await runner.handlers["coding.reply"]({ job_id: JOB, prompt: "Also on mobile" });
    await until(() => ended.length === 2);

    expect(ended[1]?.not_pushed).toContain("Nothing was pushed");
    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(reviewed);
  });

  it("gives the coding agent none of the user's git or GitHub sign-ins", async () => {
    const { home, runner, ended } = mac("probe");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const seen = readFileSync(join(home, "Atlas", "coding-jobs", JOB, "probe.txt"), "utf8");
    expect(seen).not.toMatch(/GH-SECRET|GIT-SECRET|SSH_AUTH_SOCK|helper/);
    expect(seen).not.toContain("password=");
    // Its commits are still the user's, by the name their git settings give.
    const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
    expect(git(repository, "log", "-1", "--format=%an <%ae>", BRANCH)).toBe(
      "Dana <dana@example.com>",
    );
    // The desktop pushed the Work branch with the user's own sign-in.
    expect(ended[0]).toMatchObject({
      state: "done",
      pr_url: "https://github.com/acme/site/pull/7",
    });
  });

  it("never runs a hook the job planted in its repository when the desktop pushes", async () => {
    const { scratch, github, runner, ended } = mac("hook");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    expect(existsSync(join(scratch, "hooked"))).toBe(false);
  });

  it("pushes but opens no pull request when gh isn't signed in, and says so", async () => {
    const { github, runner, ended } = mac("commit", { signedOut: true });

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    expect(ended[0]).toMatchObject({ state: "done", pr_url: null });
    expect(ended[0]?.not_pushed).toContain("gh");
    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
  });
});

// The job's box on real macOS around the pretend coding agent: its git's origin is a place outside
// the job's folder, as GitHub is, and a temporary folder of the test's own keeps the test's home
// from counting as one.
describe.runIf(process.platform === "darwin")(
  "a coding job in its box on this Mac",
  { timeout: 30_000 },
  () => {
    it("can't push to main itself; the desktop pushes its Work branch and opens its pull request", async () => {
      const { home, github, runner, ended } = mac("push-main", { box: boxed });

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const pushed = readFileSync(
        join(home, "Atlas", "coding-jobs", JOB, "state", "push.txt"),
        "utf8",
      );
      expect(pushed).not.toContain("pushed=0");
      expect(git(github, "rev-parse", "refs/heads/main")).not.toBe(ended[0]?.commits?.[0]?.sha);
      expect(ended[0]).toMatchObject({
        state: "done",
        pr_url: "https://github.com/acme/site/pull/7",
      });
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    });

    it("reads the job's repository for its progress inside the box, so nothing the job planted runs outside it", async () => {
      const { scratch, runner, ended } = mac("filter", { box: boxed });

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]?.changes?.files).toBeGreaterThan(0);
      expect(existsSync(join(scratch, "filtered"))).toBe(false);
    });
  },
);

describe("what a coding job on this Mac commits", { timeout: 30_000 }, () => {
  it("leaves the screenshots its coding agent saves in atlas-artifacts/ out, as the cloud computer does", async () => {
    const { home, runner, ended } = mac("shows");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
    expect(readFileSync(join(repository, "atlas-artifacts", "after.png"), "utf8")).toBe("png");
    const committed = git(repository, "ls-tree", "-r", "--name-only", BRANCH);
    expect(committed).toContain("fixed.txt");
    expect(committed).not.toContain("atlas-artifacts/");
  });
});
