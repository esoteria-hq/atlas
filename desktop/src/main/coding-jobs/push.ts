// How the app pushes the branch a coding job on this Mac ended on and opens its pull request, with
// the user's own sign-in, which the job's coding agent never holds (`box.ts`): from a bare copy of
// the app's own, out of the job's box, into which only the branch is fetched (git's fetch takes
// nothing but objects from the repository it reads: the job's, or a Project folder's own git
// folder, `side-copy.ts`), so no hook or setting the job put in its repository runs with the
// sign-in; its pull request opens on GitHub alone. The branch is the one the job's copy is on
// (`ended-on.ts`: its Work branch, `atlas/<job id>`, unless it made or renamed another), whatever
// it changes (.github/ too) and however the job rewrote it: the branch Atlas pushed last goes with
// `--force-with-lease` on the commit it pushed, so a rewritten branch goes, and any other as a
// plain push, which only makes it or moves it forward; so a push someone else made is never
// overwritten. The cloud computer's jobs keep the server's narrower rules
// (atlas/connections/coding_job_github.py)
// (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md,
// docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { spawn } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import type { CodingJobOnTheMac } from "../../contract/generated";
import { quoted } from "./programs";
import { COMPUTER } from "../computer-word";

/** A command line run in the user's own shell, its output and errors together. */
export type Run = (
  command: string,
  cwd: string,
) => Promise<{ code: number | null; output: string }>;

/** Where the Work branch is pushed: git's address, and, on GitHub, the repository (owner/name)
 * its pull request opens in and the branch it goes into (its default branch when none). */
export interface PushTo {
  url: string;
  pr: { repo: string; into: string | null } | null;
}

/** The branch the job ended on as it is pushed. */
export interface WorkBranch {
  jobId: string;
  /** Where the branch is fetched from: the job's repository on this Mac, or the git folder of the
   * Project folder it worked a side copy of. */
  repository: string;
  to: PushTo;
  branch: string;
  /** The commit it started from; none in a repository with no commit yet. */
  start: string | null;
  /** The commit Atlas last pushed it at, which the origin must still have for the push to go;
   * none when Atlas didn't push it last, so it goes only where the origin hasn't it or has it
   * behind. */
  lastPushed: string | null;
  title: string;
  draft: boolean;
  /** Its pull request, once one was opened. */
  prUrl: string | null;
}

/** What the job's end says of its push, and the commit its Work branch reached the origin at,
 * none when it didn't (which the job's record keeps, never its end). */
export type Pushed = Pick<CodingJobOnTheMac, "pr_url" | "not_pushed"> & { pushed: string | null };

/** Runs a program, outside any box unless `command` is boxed, its output and errors together. */
export function collected(
  command: { program: string; args: string[] },
  cwd: string,
  env: Record<string, string | undefined>,
): Promise<{ code: number | null; output: string }> {
  return new Promise((resolve) => {
    const child = spawn(command.program, command.args, {
      cwd,
      env,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    let output = "";
    child.stdout.setEncoding("utf8").on("data", (text: string) => (output += text));
    child.stderr.setEncoding("utf8").on("data", (text: string) => (output += text));
    child.on("error", (error) => resolve({ code: null, output: error.message }));
    child.on("close", (code) => resolve({ code, output }));
  });
}

// What a pull request's description says of where its code runs, as the server's says
// (atlas/connections/coding_job_github.py, RUNS_IN_CI).
const RUNS_IN_CI =
  "\n\nThis pull request's code runs in the repository's CI when it is opened and on each push, as any pull request's does: review it before you merge.";

/** The Work branch's commits since the job started (all of them in a new repository), as git
 * names the range. */
export function workRange(start: string | null, branch: string): string {
  return start ? `${start}..refs/heads/${branch}` : `refs/heads/${branch}`;
}

/** Pushes the branch from a copy in `copies` and opens (or keeps) its pull request; with no pull
 * request to open (`to.pr`), ends once pushed, saying nothing. */
export async function pushWorkBranch(
  run: Run,
  copies: string,
  work: WorkBranch,
  summary: string,
): Promise<Pushed> {
  const copy = join(copies, work.jobId);
  rmSync(copy, { recursive: true, force: true });
  mkdirSync(copy, { recursive: true, mode: 0o700 });
  try {
    return await pushFrom(run, copy, work, summary);
  } finally {
    rmSync(copy, { recursive: true, force: true });
  }
}

/** The branches a job's work reaches only through a pull request, each with why: the origin's
 * default branch, as the origin itself names it (`ls-remote`, with the user's sign-in, outside the
 * box: the job may move its copy's own `origin/HEAD`), and the branch its pull request goes into. */
async function guardedOf(run: Run, copy: string, to: PushTo): Promise<Map<string, string>> {
  const guarded = new Map<string, string>();
  const named = await run(`git ls-remote --symref ${quoted(to.url)} HEAD`, copy);
  const main = /^ref: refs\/heads\/(\S+)\s+HEAD$/m.exec(named.output)?.[1];
  if (named.code === 0 && main) guarded.set(main, "the origin's default branch");
  if (to.pr?.into) guarded.set(to.pr.into, "the branch its pull request goes into");
  return guarded;
}

async function pushFrom(
  run: Run,
  copy: string,
  work: WorkBranch,
  summary: string,
): Promise<Pushed> {
  const ref = `refs/heads/${work.branch}`;
  const notPushed = (why: string) => ({
    pr_url: null,
    not_pushed: `Nothing was pushed: ${why}`,
    pushed: null,
  });
  const made = await run("git init --quiet --bare .", copy);
  const fetched =
    made.code === 0
      ? await run(
          `git fetch --quiet --no-tags ${quoted(`file://${work.repository}`)} ${quoted(`+${ref}:${ref}`)}`,
          copy,
        )
      : made;
  const tip = fetched.code === 0 ? await run(`git rev-parse --verify ${quoted(ref)}`, copy) : null;
  if (tip === null || tip.code !== 0) {
    return notPushed(
      `Atlas couldn't take the Work branch from the job's folder: ${(tip ?? fetched).output.trim().slice(-500)}`,
    );
  }
  const guarded =
    work.lastPushed === null ? await guardedOf(run, copy, work.to) : new Map<string, string>();
  const why = guarded.get(work.branch);
  if (why !== undefined) {
    return notPushed(
      `${work.branch} is ${why}, which gets a job's work only through a pull request; the job's commits are on ${work.branch} in its folder.`,
    );
  }
  const lease =
    work.lastPushed === null ? "" : ` ${quoted(`--force-with-lease=${ref}:${work.lastPushed}`)}`;
  const pushed = await run(
    `git push --quiet${lease} ${quoted(work.to.url)} ${quoted(`${ref}:${ref}`)}`,
    copy,
  );
  if (pushed.code !== 0) {
    const said = withoutSignIns(pushed.output.trim().slice(-500));
    const why = /\(stale info\)/.test(pushed.output)
      ? `${work.branch} on the origin isn't where Atlas last pushed it: someone else pushed to it since, and Atlas doesn't overwrite that.`
      : /\((fetch first|non-fast-forward)\)/.test(pushed.output)
        ? `${work.branch} on the origin has commits the job's branch doesn't build on: someone else pushed them, and Atlas doesn't overwrite that.`
        : null;
    return notPushed(why ? `${why} git said ${said}` : `git said ${said}`);
  }
  const at = tip.output.trim();
  const pr = work.to.pr;
  if (work.prUrl || pr === null) return { pr_url: work.prUrl, not_pushed: null, pushed: at };
  const signedIn = await run("gh auth status --hostname github.com", copy);
  if (signedIn.code !== 0) {
    return {
      pr_url: null,
      not_pushed: `Atlas pushed ${work.branch} to ${pr.repo} with the user's GitHub sign-in on their ${COMPUTER}, but opened no pull request: GitHub's command-line tool (gh) isn't installed or signed in there. The user can open it from the branch on GitHub.`,
      pushed: at,
    };
  }
  const body = join(copy, "pull-request.md");
  writeFileSync(
    body,
    `${summary}${RUNS_IN_CI}\n\n---\nMade by a coding job Atlas ran on the user's ${COMPUTER}.\n`,
  );
  const into = pr.into ? ` --base ${quoted(pr.into)}` : "";
  const opened = await run(
    `gh pr create --repo ${quoted(pr.repo)} --head ${quoted(work.branch)}${into} --title ${quoted(work.title)} --body-file ${quoted(body)}${work.draft ? " --draft" : ""}`,
    copy,
  );
  const url = opened.output.match(/https:\/\/github\.com\/\S+\/pull\/\d+/)?.[0] ?? null;
  if (opened.code !== 0 || !url) {
    return {
      pr_url: null,
      not_pushed: `Atlas pushed ${work.branch}, but gh opened no pull request: ${opened.output.trim().slice(-500)}`,
      pushed: at,
    };
  }
  return { pr_url: url, not_pushed: null, pushed: at };
}

/** A query's parameter that carries a sign-in, by its name (`private_token`, `access_key`,
 * `X-Amz-Signature`, `password`). */
const SIGN_IN_PARAMETER = /token|key|secret|pass|pwd|sig|auth|credential/i;

/** What git said, without the sign-in an address in it carries: all of its host part up to the
 * last `@` (`https://name:p@ss@host`, the password's own `@` with it), and each parameter of its
 * query named as a sign-in. */
export function withoutSignIns(said: string): string {
  return said
    .replace(/(\b[a-z][a-z0-9+.-]*:\/\/)[^/?#\s]*@/gi, "$1")
    .replace(
      /(\b[a-z][a-z0-9+.-]*:\/\/[^?#\s]*)\?([^#\s'"]*)/gi,
      (_, address: string, query: string) => {
        const kept = query
          .split("&")
          .filter((parameter) => !SIGN_IN_PARAMETER.test(parameter.split("=")[0] ?? ""));
        return kept.length > 0 ? `${address}?${kept.join("&")}` : address;
      },
    );
}
