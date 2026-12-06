// How a coding job on this Mac reaches GitHub: its coding agent sees none of the user's git or
// GitHub sign-ins, and the desktop pushes the branch the job ended on (its Work branch unless it
// made or renamed another) with them, from a copy of its own, whatever the branch changes
// (.github/ too) and however the job rewrote it, but never over a push that wasn't Atlas's own
// (--force-with-lease on a branch Atlas pushed, a fast-forward on any other), and opens its pull
// request with the user's gh (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md,
// docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { collected } from "../../src/main/coding-jobs/push";
import {
  boxed,
  BRANCH,
  git,
  JOB,
  testComputer,
  pushedByTheUser,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

describe.runIf(STANDS_IN_FOR_A_MAC)("a coding job's push on this Mac", { timeout: 30_000 }, () => {
  it.each(["workflow", "codeowners"])(
    "pushes a Work branch that changes .github/ (%s)",
    async (mode) => {
      const { github, runner, ended } = testComputer(mode);

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", not_pushed: null });
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    },
  );

  it("pushes a Work branch whose job rewrote the commit it started from", async () => {
    const { home, github, runner, ended } = testComputer("rewrite");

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
    const { github, runner, ended } = testComputer("amend-later");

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
    const { scratch, github, runner, ended } = testComputer("amend-later");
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
    const { home, runner, ended } = testComputer("probe");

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
    const { scratch, github, runner, ended } = testComputer("hook");

    await runner.handlers["coding.start"](START);
    await until(() => ended.length === 1);

    expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    expect(existsSync(join(scratch, "hooked"))).toBe(false);
  });

  it("pushes but opens no pull request when gh isn't signed in, and says so", async () => {
    const { github, runner, ended } = testComputer("commit", { signedOut: true });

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
      const { home, github, runner, ended } = testComputer("push-main", { box: boxed });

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
      const { scratch, runner, ended } = testComputer("filter", { box: boxed });

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]?.changes?.files).toBeGreaterThan(0);
      expect(existsSync(join(scratch, "filtered"))).toBe(false);
    });
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "what a coding job on this Mac commits",
  { timeout: 30_000 },
  () => {
    it("leaves the screenshots its coding agent saves in atlas-artifacts/ out, as the cloud computer does", async () => {
      const { home, runner, ended } = testComputer("shows");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
      expect(readFileSync(join(repository, "atlas-artifacts", "after.png"), "utf8")).toBe("png");
      const committed = git(repository, "ls-tree", "-r", "--name-only", BRANCH);
      expect(committed).toContain("fixed.txt");
      expect(committed).not.toContain("atlas-artifacts/");
    });
  },
);

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "the branch a coding job on this Mac ended on",
  { timeout: 30_000 },
  () => {
    it("is pushed and reported when the job made it with checkout -b, its pull request opened from it", async () => {
      const { scratch, github, runner, ended } = testComputer("branch-new");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({
        state: "done",
        branch: "feature/x",
        not_pushed: null,
        pr_url: "https://github.com/acme/site/pull/7",
      });
      expect(ended[0]?.commits?.map((each) => each.subject)).toEqual(["Fix the login loop"]);
      expect(git(github, "rev-parse", "refs/heads/feature/x")).toBe(ended[0]?.commits?.[0]?.sha);
      expect(git(github, "branch", "--list", BRANCH)).toBe("");
      expect(readFileSync(join(scratch, "gh.log"), "utf8")).toContain("--head feature/x");
    });

    it("is pushed under its new name when the job renamed its Work branch", async () => {
      const { github, runner, ended } = testComputer("branch-renamed");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({
        state: "done",
        branch: "feature/renamed",
        not_pushed: null,
      });
      expect(git(github, "rev-parse", "refs/heads/feature/renamed")).toBe(
        ended[0]?.commits?.[0]?.sha,
      );
    });

    it("is the Work branch when the job ended on no branch", async () => {
      const { github, runner, ended } = testComputer("detached");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", branch: BRANCH, not_pushed: null });
      expect(git(github, "rev-parse", `refs/heads/${BRANCH}`)).toBe(ended[0]?.commits?.[0]?.sha);
    });

    it("fast-forwards a branch the user pushed first when the job built on it", async () => {
      const { home, scratch, github, runner, ended } = testComputer("branch-follow");
      const users = pushedByTheUser(scratch, github, "feature/x");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      const repository = join(home, "Atlas", "coding-jobs", JOB, "repo");
      expect(ended[0]).toMatchObject({ state: "done", branch: "feature/x", not_pushed: null });
      expect(git(github, "rev-parse", "refs/heads/feature/x")).toBe(
        git(repository, "rev-parse", "feature/x"),
      );
      expect(git(github, "rev-parse", "refs/heads/feature/x~1")).toBe(users);
    });

    it("is never the origin's default branch, which gets its work only through a pull request", async () => {
      const { github, runner, ended } = testComputer("on-main");
      const main = git(github, "rev-parse", "refs/heads/main");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", branch: "main", pr_url: null });
      expect(ended[0]?.not_pushed).toContain("Nothing was pushed");
      expect(ended[0]?.not_pushed).toContain("main is the origin's default branch");
      expect(git(github, "rev-parse", "refs/heads/main")).toBe(main);
    });

    it("leaves a branch the user pushed that the job's doesn't build on, saying why", async () => {
      const { scratch, github, runner, ended } = testComputer("branch-new");
      const users = pushedByTheUser(scratch, github, "feature/x");

      await runner.handlers["coding.start"](START);
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", branch: "feature/x", pr_url: null });
      expect(ended[0]?.not_pushed).toContain("Nothing was pushed");
      expect(ended[0]?.not_pushed).toContain("feature/x on the origin has commits");
      expect(ended[0]?.not_pushed).toContain("Atlas doesn't overwrite that");
      expect(git(github, "rev-parse", "refs/heads/feature/x")).toBe(users);
    });
  },
);

describe("what a coding job's push hears from git and gh", () => {
  it("keeps each character whole though its bytes arrive apart", async () => {
    const printsByteByByte = `
      const said = [[process.stdout, "Café — 北京 😀\\n"], [process.stderr, "erreur : déjà poussé\\n"]]
        .flatMap(([stream, text]) => [...Buffer.from(text)].map((byte) => [stream, byte]));
      const next = () => {
        const [stream, byte] = said.shift() ?? [];
        if (stream) stream.write(Buffer.from([byte]), () => setTimeout(next, 5));
      };
      next();`;

    const ran = await collected(
      { program: process.execPath, args: ["-e", printsByteByByte] },
      process.cwd(),
      { PATH: process.env["PATH"] },
    );

    expect(ran).toEqual({ code: 0, output: "Café — 北京 😀\nerreur : déjà poussé\n" });
  });
});
