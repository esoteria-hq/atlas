// What is on a coding job's pull request, read with the user's own gh outside the job's box
// (`coding.pull_request`), for the engine to tell the job's run what happened there when no webhook
// brings it (a Repository the user didn't pick for Atlas): its state, its comments, submitted
// reviews, comments on lines and failed checks on its head commit, each with the id GitHub keeps
// for it (a check's: its name and that commit) and GitHub's time for it, oldest first, as plain
// words with no sign-in in them. Two of the user's GitHub requests: `gh pr view`, and `gh api` for
// the comments on lines, which the view doesn't carry. gh runs in a fresh empty folder of the
// app's own, removed after, never in the job's folder, whose files the job's coding agent wrote
// (a `.git` or gh config there must not steer the user's gh).
import { mkdirSync, rmSync } from "node:fs";
import { join } from "node:path";
import type {
  CodingPullRequestResult,
  FailedCheckConclusion,
  PullRequestItem,
  PullRequestReviewState,
  PullRequestState,
} from "../../contract/generated";
import { isRecord, isString, readJson } from "../../shared/narrow";
import { DeviceRefused } from "../device/asks";
import { jsonLines, quoted } from "./programs";
import { type Run, withoutSignIns } from "./push";

const PULL_REQUEST = /^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)\/?$/;
const VIEWED = "state,isDraft,headRefOid,comments,reviews,statusCheckRollup";
const REVIEWED: Record<string, PullRequestReviewState> = {
  APPROVED: "approved",
  CHANGES_REQUESTED: "changes_requested",
  COMMENTED: "commented",
  DISMISSED: "dismissed",
};
// How a check ended when it failed: a check run's conclusion, and a commit status that failed or
// errored.
const FAILED: Record<string, FailedCheckConclusion> = {
  FAILURE: "failure",
  TIMED_OUT: "timed_out",
  STARTUP_FAILURE: "startup_failure",
  ERROR: "failure",
};
const REVIEW_COMMENT =
  "{id, path, line, original_line, body, html_url, login: .user.login, created_at}";

/** One thing on the pull request, and when it happened, for the order. */
interface Dated {
  item: PullRequestItem;
  at: string;
}

/** The pull request at `url` as the user's gh reads it now, gh running in a fresh folder under
 * `pushes` (the app's own place for a job's pushes). Refuses (`DeviceRefused`) as `not_found` a
 * job with no pull request on GitHub, and as `failed` while gh can't read it. */
export async function readPullRequest(
  run: Run,
  jobId: string,
  url: string | null | undefined,
  pushes: string,
): Promise<CodingPullRequestResult> {
  const found = url ? PULL_REQUEST.exec(url) : null;
  if (!url || !found)
    throw new DeviceRefused("not_found", "This coding job opened no pull request.");
  const cwd = join(pushes, `${jobId}-read`);
  rmSync(cwd, { recursive: true, force: true });
  mkdirSync(cwd, { recursive: true, mode: 0o700 });
  try {
    return await read(run, jobId, url, `${found[1]}/pulls/${found[2]}`, cwd);
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
}

async function read(
  run: Run,
  jobId: string,
  url: string,
  pull: string,
  cwd: string,
): Promise<CodingPullRequestResult> {
  const viewed = await run(`gh pr view ${quoted(url)} --json ${VIEWED}`, cwd);
  const view = viewed.code === 0 ? readJson(viewed.output) : undefined;
  if (!isRecord(view)) throw unread(viewed.output);
  const lines = await run(
    `gh api --paginate repos/${pull}/comments --jq ${quoted(`.[] | ${REVIEW_COMMENT}`)}`,
    cwd,
  );
  if (lines.code !== 0) throw unread(lines.output);
  const head = isString(view.headRefOid) ? view.headRefOid : "";
  const dated = [
    ...records(view.comments).flatMap(comment),
    ...records(view.reviews).flatMap(review),
    ...jsonLines(lines.output).flatMap(reviewComment),
    ...records(view.statusCheckRollup).flatMap((each) => failedCheck(each, head)),
  ];
  return {
    job_id: jobId,
    state: stateOf(view),
    items: dated.sort((one, other) => one.at.localeCompare(other.at)).map((each) => each.item),
  };
}

function unread(said: string): DeviceRefused {
  const why = withoutSignIns(said.trim().slice(-300)) || "it said nothing";
  return new DeviceRefused("failed", `gh couldn't read the pull request now: ${why}`);
}

function stateOf(view: Record<string, unknown>): PullRequestState {
  if (view.state === "MERGED") return "merged";
  if (view.state === "CLOSED") return "closed";
  return view.isDraft === true ? "draft" : "open";
}

function comment(said: Record<string, unknown>): Dated[] {
  if (!isString(said.id)) return [];
  const item: PullRequestItem = {
    kind: "comment",
    id: said.id,
    login: loginOf(said.author),
    body: text(said.body),
    url: link(said.url),
  };
  return dated(item, text(said.createdAt));
}

function review(said: Record<string, unknown>): Dated[] {
  const state = isString(said.state) ? REVIEWED[said.state] : undefined;
  if (!isString(said.id) || !state) return [];
  const item: PullRequestItem = {
    kind: "review",
    id: said.id,
    login: loginOf(said.author),
    state,
    body: text(said.body),
    url: link(said.url),
  };
  return dated(item, text(said.submittedAt));
}

function reviewComment(said: Record<string, unknown>): Dated[] {
  if (typeof said.id !== "number" && !isString(said.id)) return [];
  const line = typeof said.line === "number" ? said.line : said.original_line;
  const item: PullRequestItem = {
    kind: "review_comment",
    id: String(said.id),
    login: isString(said.login) ? said.login : "Someone",
    path: text(said.path),
    line: typeof line === "number" ? line : null,
    body: text(said.body),
    url: link(said.html_url),
  };
  return dated(item, text(said.created_at));
}

/** A check run, or a commit status, that failed on the head commit. */
function failedCheck(said: Record<string, unknown>, head: string): Dated[] {
  const name = said.__typename === "StatusContext" ? said.context : said.name;
  const ended = said.__typename === "StatusContext" ? said.state : said.conclusion;
  const conclusion = isString(ended) ? FAILED[ended] : undefined;
  if (!isString(name) || !conclusion || !head) return [];
  const item: PullRequestItem = {
    kind: "failed_check",
    id: `${name}@${head}`,
    name,
    conclusion,
    head_sha: head,
    url: link(said.__typename === "StatusContext" ? said.targetUrl : said.detailsUrl),
  };
  return dated(item, text(said.completedAt) || text(said.startedAt));
}

/** The item with GitHub's time on it (null when GitHub gave none), and that time for the order. */
function dated(item: PullRequestItem, at: string): Dated[] {
  return [{ item: { ...item, at: at || null }, at }];
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter(isRecord) : [];
}

function loginOf(author: unknown): string {
  return isRecord(author) && isString(author.login) ? author.login : "Someone";
}

function text(value: unknown): string {
  return isString(value) ? withoutSignIns(value) : "";
}

function link(value: unknown): string | null {
  return isString(value) && value ? withoutSignIns(value) : null;
}
