// The branch a coding job's copy is on as its turn ends, which the app pushes and the job's end
// names: read as text from the HEAD file git keeps for the copy where the job can't point the app
// elsewhere (a side copy's own folder in the project's git folder, never the side copy's `.git`
// file; a clone's `.git/HEAD`), never through a link, and taken only when git outside the box calls
// it a branch name; the Work branch when the copy is on no branch
// (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
import { closeSync, constants, fstatSync, openSync, readSync } from "node:fs";
import { join } from "node:path";
import { REPOSITORY } from "./box";
import { quoted } from "./programs";
import type { Run } from "./push";
import { GIT } from "./side-copy";
import type { Kept } from "./turn";

/** The branch the job in `folder` ended its turn on, else its Work branch. */
export async function endedOn(
  run: Run,
  kept: Pick<Kept, "project" | "work_branch">,
  folder: string,
): Promise<string> {
  const gitFolder = kept.project ? kept.project.admin : join(folder, REPOSITORY, ".git");
  const head = gitFolder === null ? "" : headText(join(gitFolder, "HEAD"));
  const named = /^ref: refs\/heads\/(\S+)\n?$/.exec(head)?.[1];
  if (!named || named === kept.work_branch) return kept.work_branch;
  const checked = await run(`${GIT} check-ref-format --branch ${quoted(named)}`, folder);
  return checked.code === 0 && checked.output.trim() === named ? named : kept.work_branch;
}

/** The start of a HEAD file, read only when it is a plain file (never a link, nor a pipe that
 * would hold the read forever); "" otherwise. */
function headText(path: string): string {
  let fd: number;
  try {
    fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  } catch {
    return "";
  }
  try {
    if (!fstatSync(fd).isFile()) return "";
    const buffer = Buffer.alloc(1024);
    return buffer.toString("utf8", 0, readSync(fd, buffer, 0, buffer.length, 0));
  } finally {
    closeSync(fd);
  }
}
