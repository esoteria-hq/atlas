// Where a coding job on this Mac in a cloned Repository starts, as on the cloud computer: its Work
// branch from the origin's branch its start names, its pull request into that branch; from a tag
// or commit the Repository has, its pull request into the default branch; and a ref it hasn't
// fails the job before its coding agent runs.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import {
  BRANCH,
  git,
  testComputer,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

/** Pushes a `release` branch a commit ahead of `main` to the test's GitHub, tagged `v1.0`; its
 * commit. */
function released(scratch: string, github: string): string {
  const seed = join(scratch, "seed");
  git(seed, "checkout", "--quiet", "-b", "release");
  writeFileSync(join(seed, "release.txt"), "1.0\n");
  git(seed, "add", "release.txt");
  git(seed, "commit", "--quiet", "-m", "Release 1.0");
  git(seed, "tag", "v1.0");
  git(seed, "push", "--quiet", github, "HEAD:refs/heads/release", "refs/tags/v1.0");
  return git(seed, "rev-parse", "HEAD");
}

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "where a coding job in a cloned Repository starts on this Mac",
  { timeout: 30_000 },
  () => {
    it("starts from the branch its start names and opens its pull request into it", async () => {
      const { scratch, github, runner, ended } = testComputer("commit");
      const release = released(scratch, github);

      await runner.handlers["coding.start"]({ ...START, starting_ref: "release" });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", not_pushed: null });
      expect(git(github, "rev-parse", `${BRANCH}~1`)).toBe(release);
      expect(ended[0]?.commits).toHaveLength(1);
      expect(readFileSync(join(scratch, "gh.log"), "utf8")).toContain(
        `pr create --repo acme/site --head ${BRANCH} --base release --title Fix the login loop`,
      );
    });

    it("starts from a tag the Repository has and opens its pull request into its default branch", async () => {
      const { scratch, github, runner, ended } = testComputer("commit");
      const release = released(scratch, github);

      await runner.handlers["coding.start"]({ ...START, starting_ref: "v1.0" });
      await until(() => ended.length === 1);

      expect(ended[0]).toMatchObject({ state: "done", not_pushed: null });
      expect(git(github, "rev-parse", `${BRANCH}~1`)).toBe(release);
      expect(readFileSync(join(scratch, "gh.log"), "utf8")).toContain(
        `pr create --repo acme/site --head ${BRANCH} --title Fix the login loop`,
      );
    });

    it("fails before its coding agent runs when the Repository has no such ref, saying so", async () => {
      const { scratch, github, runner, ended } = testComputer("commit");

      await runner.handlers["coding.start"]({ ...START, starting_ref: "nope" });
      await until(() => ended.length === 1);

      expect(ended[0]?.state).toBe("failed");
      expect(ended[0]?.error).toContain("acme/site has no branch or commit nope");
      expect(existsSync(join(scratch, "agent.log"))).toBe(false);
      expect(git(github, "branch", "--list", BRANCH)).toBe("");
    });
  },
);
