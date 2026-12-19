// The box a coding job's commands run inside, as the job runner (`jobs.ts`) takes it from the
// device: the Mac's sandbox-exec (`box.ts`) or Linux's bubblewrap (`linux-box.ts`), each a boxed
// command or a refusal, never an unboxed run
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md).
import type { MacCodingAgent } from "../../contract/generated";
import type { ProjectGit } from "./box";

/** What the box is made for: the job's folder, its own temporary folder (`jobTemp`), the Project
 * folder it works a side copy of and the PATH its commands get. */
export interface BoxedJob {
  folder: string;
  agent: MacCodingAgent;
  temp: string;
  project: ProjectGit | null;
  path: string | undefined;
  stateDirs?: readonly string[] | undefined;
  /** True when a Pi job runs on Atlas's model relay and needs neither `~/.pi` nor shell keys. */
  relayed?: boolean | undefined;
  /** True when `folder` itself is the writable workspace (Atlas Code) rather than holding
   * `repo/` and `state/` subdirectories. */
  wholeFolder?: boolean | undefined;
}

export interface Command {
  program: string;
  args: string[];
}

export interface JobBox {
  /** The program a command line of the job runs inside, with its arguments before the shell's
   * program; or why this computer can't make it (no sandbox-exec, no bubblewrap), which ends the
   * job. */
  around(job: BoxedJob): Command | { refused: string };
  /** Whether stopping the box's own process ends everything the job started in it (Linux's pid
   * namespace), so nothing it started strays outside its process group (`strays.ts`). */
  holdsAll: boolean;
}

/** The job's box couldn't be made, for the reason it gives. */
export class NoBox extends Error {}

/** `shell`'s command line inside the job's box, or as it is with no box (only a test has none);
 * refused (`NoBox`) where the box can't be made. */
export function inBox(box: JobBox | undefined, job: BoxedJob, shell: Command): Command {
  const boxed = box?.around(job);
  if (!boxed) return shell;
  if ("refused" in boxed) throw new NoBox(boxed.refused);
  return { program: boxed.program, args: [...boxed.args, shell.program, ...shell.args] };
}
