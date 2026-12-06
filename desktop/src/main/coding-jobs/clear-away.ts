// A coding job's folder on this Mac cleared away: all of it when the job is deleted
// (`coding.remove`), and only a Project folder job's side copy and temporary folder once the job
// finished and the branch it ended on is done, so they don't pile up and the user can delete the
// branch (git refuses to delete a branch a worktree has checked out). The branch itself is never
// deleted, and a working job's side copy never goes. Removal never follows a link the job planted.
// git runs on the project out of the box with no hook and no file system monitor (`GIT`), from the
// project's own git folder as the job's record keeps it, never through the side copy's `.git`
// file, which the job may have rewritten; the project's git is told the side copy is gone with
// `git worktree prune`
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import {
  existsSync,
  lstatSync,
  readdirSync,
  readFileSync,
  realpathSync,
  rmSync,
  statSync,
} from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { DeviceRefused } from "../device/asks";
import { REPOSITORY, removeTemp } from "./box";
import { quoted } from "./programs";
import type { Run } from "./push";
import { GIT, type SideCopy } from "./side-copy";
import { type Kept, pushedOf } from "./turn";

/** Why the branch a finished job ended on is done: its project or the branch is gone, the branch is
 * merged into the branch the job targets, its pull request was merged or closed (a squash or a
 * rebase merge leaves the branch unmerged), or the branch it pushed is gone from the origin. */
export type Done =
  | "project_gone"
  | "branch_gone"
  | "merged"
  | "pull_request_merged"
  | "pull_request_closed"
  | "gone_from_origin";

const JOB_ID = /^job-[0-9a-f]{8,64}$/;

/** Removes the job's folder in `jobs`, its record and its repository or side copy with it; a
 * Project folder's git is told the side copy is gone first, the record kept until it is, so
 * asking again finishes what a failure left. Whether there was a folder to remove. Refuses
 * (`DeviceRefused`) a job id that isn't one, and a project whose git refused. */
export async function removeJob(
  run: Run,
  jobs: string,
  jobId: string,
  project: SideCopy | undefined,
): Promise<boolean> {
  if (!JOB_ID.test(jobId)) throw new DeviceRefused("bad_request", `${jobId} isn't a coding job.`);
  const folder = join(jobs, jobId);
  if (lstatOrNull(folder) === null) return false;
  if (project) {
    rmSync(join(folder, REPOSITORY), { recursive: true, force: true });
    const refused = await pruned(run, project, join(folder, REPOSITORY));
    if (refused !== null) {
      throw new DeviceRefused(
        "failed",
        `Atlas couldn't tell the project ${project.name} its side copy is gone, so the job's folder stays: ${refused}`,
      );
    }
  }
  rmSync(folder, { recursive: true, force: true });
  return true;
}

export interface ClearAwayPorts {
  /** The folder every coding job's folder is in. */
  jobs: string;
  /** A job's record, as its folder keeps it. */
  read(jobId: string): Kept | null;
  /** Keeps a job's record in its folder. */
  keep(kept: Kept): void;
  /** Whether a job is working (or waiting its turn) now. */
  working(jobId: string): boolean;
  /** The user's own shell, outside the box. */
  run: Run;
  /** The job's own temporary folder (`jobTemp`). */
  temp(jobId: string): string;
}

/** Clears away the side copy and temporary folder of each finished Project folder job whose
 * branch is done, keeping its record and transcript; one that fails is logged and tried again the
 * next time. */
export async function clearDoneSideCopies(ports: ClearAwayPorts): Promise<void> {
  if (!existsSync(ports.jobs)) return;
  for (const name of readdirSync(ports.jobs)) {
    const kept = ports.read(name);
    if (!kept?.project || !kept.end || ports.working(name)) continue;
    try {
      await clearIfDone(ports, kept, kept.project);
    } catch (error) {
      console.warn(`[coding-jobs] ${name}: its side copy wasn't cleared away: ${String(error)}`);
    }
  }
}

async function clearIfDone(ports: ClearAwayPorts, kept: Kept, project: SideCopy): Promise<void> {
  const side = join(ports.jobs, kept.job_id, REPOSITORY);
  if (lstatOrNull(side) !== null) {
    const done = await doneBecause(ports.run, kept, project);
    // Checked again with nothing awaited before the removal: a follow-up may have started it.
    if (done === null || ports.working(kept.job_id)) return;
    rmSync(side, { recursive: true, force: true });
    removeTemp(ports.temp(kept.job_id));
    console.info(`[coding-jobs] ${kept.job_id}: cleared away its side copy (${done})`);
  } else if (project.admin === null || lstatOrNull(project.admin) === null) {
    return;
  }
  const refused = await pruned(ports.run, project, side);
  if (refused !== null) throw new Error(`git worktree prune said ${refused}`);
  // git gives the freed name to the next worktree whose folder is named as the side copy's was.
  const now = ports.read(kept.job_id);
  if (now?.project && !ports.working(kept.job_id))
    ports.keep({ ...now, project: { ...now.project, admin: null } });
}

/** Why the branch the job ended on (its Work branch unless it made or renamed another) is done,
 * read from the project's own git folder and, for a branch Atlas pushed, its origin and pull
 * request with the user's own sign-in; null while it isn't, or can't be told. */
export async function doneBecause(run: Run, kept: Kept, project: SideCopy): Promise<Done | null> {
  if (isGone(project.common)) return "project_gone";
  const git = (args: string) =>
    run(`${GIT} --git-dir=${quoted(project.common)} ${args}`, project.common);
  const branch = `refs/heads/${kept.branch ?? kept.work_branch}`;
  const there = await git(`rev-parse --verify --quiet ${quoted(branch)}`);
  if (there.code === 1 && !there.output.trim()) return "branch_gone";
  if (there.code !== 0) return null;
  for (const target of await targetsOf(git, project)) {
    if ((await git(`merge-base --is-ancestor ${quoted(branch)} ${quoted(target)}`)).code === 0) {
      return "merged";
    }
  }
  const pushed = pushedOf(kept, kept.branch ?? kept.work_branch);
  if (pushed?.prUrl) {
    const asked = await run(
      `gh pr view ${quoted(pushed.prUrl)} --json state --jq .state`,
      project.common,
    );
    const state = asked.code === 0 ? asked.output.trim() : "";
    if (state === "MERGED") return "pull_request_merged";
    if (state === "CLOSED") return "pull_request_closed";
    if (state === "OPEN") return null;
  }
  if (!pushed?.pushed && !pushed?.prUrl) return null;
  const origin = await git(`ls-remote --heads origin ${quoted(branch)}`);
  return origin.code === 0 && !origin.output.trim() ? "gone_from_origin" : null;
}

/** The refs the branch counts as merged into: the branch the job targets, and the project's
 * default branch (the origin's, else the one its checkout is on), each in the project and as the
 * origin last had it. */
async function targetsOf(git: (args: string) => ReturnType<Run>, project: SideCopy) {
  const fallback =
    (await git("symbolic-ref --quiet --short refs/remotes/origin/HEAD")).output.trim() ||
    (await git("symbolic-ref --quiet --short HEAD")).output.trim();
  const names = [project.into, fallback.replace(/^origin\//, "")].filter(
    (name): name is string => !!name,
  );
  return [...new Set(names)].flatMap((name) => [
    `refs/heads/${name}`,
    `refs/remotes/origin/${name}`,
  ]);
}

/** Tells the project's git which of its side copies are gone (`git worktree prune`, which
 * forgets only a worktree whose folder isn't there and that isn't locked); nothing for a project
 * that is gone itself. A lock the job made in its side copy's own folder (`git worktree lock`),
 * which its box writes, is removed first, while that folder is still the one for the job's side
 * copy at `side`. What git said when it refused, else null. */
async function pruned(run: Run, project: SideCopy, side: string): Promise<string | null> {
  if (isGone(project.common)) return null;
  if (project.admin && isFor(project.admin, side))
    rmSync(join(project.admin, "locked"), { recursive: true, force: true });
  const said = await run(
    `${GIT} --git-dir=${quoted(project.common)} worktree prune`,
    project.common,
  );
  return said.code === 0 ? null : said.output.trim().slice(-500) || "nothing";
}

/** Whether a worktree's own folder in a project's git (`admin`) is for the worktree at `side`, by
 * the `.git` its `gitdir` names, as the job's folder is spelled or where it really is. */
function isFor(admin: string, side: string): boolean {
  let named: string;
  try {
    named = resolve(admin, readFileSync(join(admin, "gitdir"), "utf8").trim());
  } catch {
    return false;
  }
  const spellings = [side];
  try {
    spellings.push(join(realpathSync(dirname(side)), basename(side)));
  } catch {
    // The job's folder is gone: only its own spelling is left.
  }
  return spellings.some((spelled) => named === join(spelled, ".git"));
}

/** Whether nothing is at `path`; a folder macOS keeps Atlas out of is there. */
function isGone(path: string): boolean {
  try {
    return statSync(path, { throwIfNoEntry: false }) === undefined;
  } catch {
    return false;
  }
}

function lstatOrNull(path: string) {
  try {
    return lstatSync(path);
  } catch {
    return null;
  }
}
