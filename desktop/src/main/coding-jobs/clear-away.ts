// A coding job's folder on this Mac removed when the job is deleted (`coding.remove`): its record
// and its repository or side copy, never following a link the job planted, and a Project folder's
// git told the side copy is gone (`git worktree prune`), so the user can delete its Work branch
// (git refuses to delete a branch a worktree has checked out). The branch itself stays. git runs on
// the project out of the box with no hook and no file system monitor (`GIT`), from the project's
// own git folder as the job's record keeps it, never through the side copy's `.git` file, which
// the job may have rewritten
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { lstatSync, rmSync, statSync } from "node:fs";
import { join } from "node:path";
import { DeviceRefused } from "../device/asks";
import { REPOSITORY } from "./box";
import { quoted } from "./programs";
import type { Run } from "./push";
import { GIT, type SideCopy } from "./side-copy";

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
    const refused = await pruned(run, project);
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

/** Tells the project's git which of its side copies are gone (`git worktree prune`, which
 * forgets only a worktree whose folder isn't there); nothing for a project that is gone itself.
 * What git said when it refused, else null. */
async function pruned(run: Run, project: SideCopy): Promise<string | null> {
  if (isGone(project.common)) return null;
  const said = await run(
    `${GIT} --git-dir=${quoted(project.common)} worktree prune`,
    project.common,
  );
  return said.code === 0 ? null : said.output.trim().slice(-500) || "nothing";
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
