// How a coding job on this Mac reaches GitHub: its coding agent sees none of the user's git or
// GitHub sign-ins, and the desktop pushes the Work branch alone with them, from a copy of its own,
// refusing a change under .github/ or a rewritten start as the server does for a cloud job, and
// opens its pull request with the user's gh (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { BRANCH, boxed, git, JOB, mac, START, stopRunners, until } from "./coding-jobs-mac";

afterEach(stopRunners);

describe("a coding job's push on this Mac", { timeout: 30_000 }, () => {
  it.each(["workflow", "codeowners"])(
    "pushes nothing that changes anything under .github/ (%s)",
    async (mode) => {
      const { github, runner, ended } = mac(mode);

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("done");
      expect(ended[0]?.not_pushed).toContain("change .github/");
      expect(() =>
        git(github, "rev-parse", "--verify", "--quiet", `refs/heads/${BRANCH}`),
      ).toThrow();
    },
  );

  it("pushes nothing when the job rewrote the commit it started from", async () => {
    const { github, runner, ended } = mac("rewrite");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    expect(ended[0]?.not_pushed).toContain("rewrote the history it started from");
    expect(() => git(github, "rev-parse", "--verify", "--quiet", `refs/heads/${BRANCH}`)).toThrow();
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
