// What is on a coding job's pull request, read with the user's own gh outside the job's box
// (`coding.pull_request`), for the engine to tell the job's run of news no webhook brings: the pull
// request's state, its comments, submitted reviews, comments on lines and failed checks, each with
// GitHub's own id and the time GitHub gives it, oldest first, as plain words with no sign-in in
// them; gh runs in a fresh folder of the app's own, never in the job's, which its coding agent
// writes.
import { existsSync, readFileSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import {
  JOB,
  STANDS_IN_FOR_A_MAC,
  START,
  stopRunners,
  testComputer,
  until,
} from "./coding-jobs-mac";

afterEach(stopRunners);

const HEAD = "c".repeat(40);
const PR = "https://github.com/acme/site/pull/7";

/** The pull request as `gh pr view --json` gives it, `state` and `isDraft` as said. */
function viewed(state: string, isDraft = false, more: Record<string, unknown> = {}) {
  return JSON.stringify({
    state,
    isDraft,
    headRefOid: HEAD,
    comments: [],
    reviews: [],
    statusCheckRollup: [],
    ...more,
  });
}

/** A job done on this Mac whose pull request is acme/site#7, gh reading it as `view` says. */
async function doneWith(view: string, reviewComments: Record<string, unknown>[] = []) {
  const made = testComputer("commit");
  await made.runner.handlers["coding.start"](START);
  await until(() => made.ended.length === 1);
  expect(made.ended[0]?.pr_url).toBe(PR);
  writeFileSync(join(made.scratch, "pr-view.json"), view);
  const lines = reviewComments.map((each) => JSON.stringify(each)).join("\n");
  writeFileSync(join(made.scratch, "review-comments.jsonl"), lines);
  return made;
}

describe.runIf(STANDS_IN_FOR_A_MAC)(
  "a coding job's pull request read on this Mac",
  { timeout: 30_000 },
  () => {
    it("is its state and what is on it, oldest first, with no sign-in in any of it", async () => {
      const view = viewed("OPEN", false, {
        comments: [
          {
            id: "IC_2",
            author: { login: "dana" },
            body: "Pushed from https://dana:GH-SECRET@github.com/acme/site.git, please add a test.",
            createdAt: "2026-12-05T10:05:00Z",
            url: `${PR}#issuecomment-2`,
          },
        ],
        reviews: [
          {
            id: "PRR_1",
            author: { login: "sam" },
            body: "Looks right.",
            state: "APPROVED",
            submittedAt: "2026-12-05T10:01:00Z",
          },
          { id: "PRR_9", author: { login: "dana" }, body: "Draft words", state: "PENDING" },
        ],
        statusCheckRollup: [
          {
            __typename: "CheckRun",
            name: "test",
            status: "COMPLETED",
            conclusion: "FAILURE",
            completedAt: "2026-12-05T10:03:00Z",
            detailsUrl: "https://github.com/acme/site/actions/runs/7",
          },
          { __typename: "CheckRun", name: "lint", status: "COMPLETED", conclusion: "SUCCESS" },
          { __typename: "CheckRun", name: "build", status: "IN_PROGRESS", conclusion: "" },
          {
            __typename: "StatusContext",
            context: "ci/circleci",
            state: "ERROR",
            startedAt: "2026-12-05T10:04:00Z",
            targetUrl: "https://circleci.com/7",
          },
        ],
      });
      const comment = {
        id: 101,
        path: "login.py",
        line: 3,
        original_line: 3,
        body: "Off by one here.",
        html_url: `${PR}#discussion_r101`,
        login: "sam",
        created_at: "2026-12-05T10:02:00Z",
      };
      const { runner, scratch } = await doneWith(view, [comment]);

      const read = await runner.handlers["coding.pull_request"]({ job_id: JOB });

      expect(read).toEqual({
        job_id: JOB,
        state: "open",
        items: [
          {
            kind: "review",
            id: "PRR_1",
            login: "sam",
            state: "approved",
            body: "Looks right.",
            url: null,
            at: "2026-12-05T10:01:00Z",
          },
          {
            kind: "review_comment",
            id: "101",
            login: "sam",
            path: "login.py",
            line: 3,
            body: "Off by one here.",
            url: `${PR}#discussion_r101`,
            at: "2026-12-05T10:02:00Z",
          },
          {
            kind: "failed_check",
            id: `test@${HEAD}`,
            name: "test",
            conclusion: "failure",
            head_sha: HEAD,
            url: "https://github.com/acme/site/actions/runs/7",
            at: "2026-12-05T10:03:00Z",
          },
          {
            kind: "failed_check",
            id: `ci/circleci@${HEAD}`,
            name: "ci/circleci",
            conclusion: "failure",
            head_sha: HEAD,
            url: "https://circleci.com/7",
            at: "2026-12-05T10:04:00Z",
          },
          {
            kind: "comment",
            id: "IC_2",
            login: "dana",
            body: "Pushed from https://github.com/acme/site.git, please add a test.",
            url: `${PR}#issuecomment-2`,
            at: "2026-12-05T10:05:00Z",
          },
        ],
      });
      expect(JSON.stringify(read)).not.toContain("GH-SECRET");
      const asked = readFileSync(join(scratch, "gh.log"), "utf8");
      expect(asked).toContain(`pr view ${PR} --json`);
      expect(asked).toContain("api --paginate repos/acme/site/pulls/7/comments");
    });

    it("runs gh in a fresh folder of the app's own, gone after, never in the job's folder", async () => {
      const { runner, scratch, home } = await doneWith(viewed("OPEN"));
      writeFileSync(join(scratch, "gh-where.log"), "");

      await runner.handlers["coding.pull_request"]({ job_id: JOB });

      const where = readFileSync(join(scratch, "gh-where.log"), "utf8").trim().split("\n");
      const job = realpathSync(join(home, "Atlas", "coding-jobs", JOB));
      expect(where).toHaveLength(2);
      for (const folder of where) {
        expect(folder.startsWith(job)).toBe(false);
        expect(existsSync(folder)).toBe(false);
      }
    });

    it.each([
      ["MERGED", false, "merged"],
      ["CLOSED", false, "closed"],
      ["OPEN", true, "draft"],
    ])("says a pull request GitHub calls %s (draft %s) is %s", async (state, isDraft, said) => {
      const { runner } = await doneWith(viewed(state, isDraft));

      const read = await runner.handlers["coding.pull_request"]({ job_id: JOB });

      expect(read).toEqual({ job_id: JOB, state: said, items: [] });
    });

    it("refuses a job this Mac doesn't have as not found, so the engine stops asking", async () => {
      const { runner } = testComputer("commit");

      const asking = runner.handlers["coding.pull_request"]({ job_id: "job-ffffffffffffffff" });

      await expect(asking).rejects.toBeInstanceOf(DeviceRefused);
      await expect(asking).rejects.toMatchObject({ code: "not_found" });
    });

    it("refuses as failed while gh can't read it, so the engine asks later", async () => {
      const { runner, scratch } = await doneWith(viewed("OPEN"));
      rmSync(join(scratch, "pr-view.json"));

      const asking = runner.handlers["coding.pull_request"]({ job_id: JOB });

      await expect(asking).rejects.toMatchObject({ code: "failed" });
    });
  },
);
