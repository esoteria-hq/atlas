// A coding job's folder on this Mac cleared away: all of it when the job is deleted, and only a
// Project folder job's side copy and temporary folder once its branch is done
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

/**
 * Why a finished job's branch is done: its project or branch is gone, it is merged into its target,
 * its pull request was merged or closed (a squash leaves it unmerged), or the origin lost it. */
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
  project: SideCopy | null | undefined,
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
  jobs: string;
  read(jobId: string): Kept | null;
  /** Keeps a job's record in its folder. */
  keep(kept: Kept): void;
  /** Whether a job is working (or waiting its turn) now. */
  working(jobId: string): boolean;
  /** The user's own shell, outside the box. */
  run: Run;
  temp(jobId: string): string;
}

/** Clears away the side copy and temporary folder of each finished Project folder job whose
 * branch is done, keeping its record and transcript; one that fails is logged and tried again the
 * next time. */
export async function clearDoneSideCopies(ports: ClearAwayPorts): Promise<void> {
  if (!existsSync(ports.jobs)) return;
  for (const name of readdirSync(ports.jobs)) {
    const kept = ports.read(name);
    if (!kept?.project || kept.workspace_mode === "direct" || !kept.end || ports.working(name))
      continue;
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

// `git worktree prune` forgets only a worktree whose folder isn't there and that isn't locked, so
// the lock the job's box made in its side copy's own folder goes first, while that folder is still
// the job's side copy at `side`.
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

// A folder macOS keeps Atlas out of still counts as there.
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
