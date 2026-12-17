// The branch a coding job's copy is on as its turn ends, read as text from git's HEAD file where
// the
// job can't point the app elsewhere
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
  kept: Pick<Kept, "project" | "work_branch"> & Partial<Pick<Kept, "workspace_mode">>,
  folder: string,
): Promise<string> {
  const head =
    kept.workspace_mode === "direct" && kept.project
      ? headText(join(kept.project.folder, ".git", "HEAD")) ||
        headText(join(kept.project.common, "HEAD"))
      : (() => {
          const gitFolder = kept.project ? kept.project.admin : join(folder, REPOSITORY, ".git");
          return gitFolder === null ? "" : headText(join(gitFolder, "HEAD"));
        })();
  const named = /^ref: refs\/heads\/(\S+)\n?$/.exec(head)?.[1];
  if (!named || named === kept.work_branch) return kept.work_branch;
  const checked = await run(`${GIT} check-ref-format --branch ${quoted(named)}`, folder);
  return checked.code === 0 && checked.output.trim() === named ? named : kept.work_branch;
}

// Only a plain file: never a link, nor a pipe that would hold the read forever.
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
