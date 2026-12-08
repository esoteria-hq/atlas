// A coding job's turn on this Mac, as `jobs.ts` and the two ways a turn runs share it.
import type { ChildProcess } from "node:child_process";
import { constants, openSync, readFileSync } from "node:fs";
import type {
  CodingAttachment,
  CodingHarnessSpec,
  CodingJobOnTheMac,
  CodingRelay,
  CodingStartParams,
  CodingWire,
  MacCodingAgent,
  MacReplyMode,
} from "../../contract/generated";
import { COMPUTER } from "../computer-word";
import { isRecord, readJson } from "../../shared/narrow";
import type { Identity } from "./box";
import type { OpenCodeServer, PromptFile } from "./opencode";
import type { Line, Outcome, Shown } from "./programs";
import type { SideCopy, TurnLocks } from "./side-copy";

/** What a job keeps in its folder (`job.json`). */
export interface Kept {
  job_id: string;
  agent: MacCodingAgent;
  repo: string | null;
  work_branch: string;
  title: string;
  draft: boolean;
  brief: string;
  /** Atlas's coding agent's model relay; its token is never kept (`Live`'s tokens). */
  relay_url: string | null;
  /** The API its relay takes its calls on; a job kept before this was recorded took the
   * Responses API. */
  relay_wire?: CodingWire;
  session: string | null;
  /** Whether its session was taken, so a later process takes it up again; a job kept before this
   * was recorded has taken it once it took a second turn. */
  resumable?: boolean;
  /** The model the user named for their own coding agent; none leaves it the agent's own. */
  model?: string | null;
  /** Custom ACP harness specification when `agent === "acp"`. */
  harness?: CodingHarnessSpec | null;
  /** The commit it started from; none in a new repository. */
  start: string | null;
  /** The branch, tag or commit its start named to start from; none for where its repository or
   * project is. */
  starting_ref?: string | null;
  /** The branch a clone's pull request goes into, read once it was cloned: the starting ref's
   * branch; none for the default branch. */
  into?: string | null;
  /** The user's Project folder it works a side copy of; none for a clone or a new repository. */
  project?: SideCopy;
  /** Who its commits are by, read once its repository was made; a job kept before this was
   * recorded keeps them in its repository's own settings. */
  identity?: Identity | null;
  /** Turns taken, each with its prompt in `turn-<n>.txt`. */
  turns: number;
  /** The ref locks in its project's git folder as its running turn started, kept here, where its
   * box can't write, so the ones the turn left are removed as it ends, or as Atlas starts again
   * when Atlas quit while it ran; none while no turn runs. */
  turn_locks?: TurnLocks;
  /** The branch its copy was on as its last turn ended (`ended-on.ts`), which Atlas pushes and a
   * cleared-away side copy is made on again; the Work branch until a turn ended. */
  branch?: string;
  /** The branch Atlas last pushed (`pushed`, `pushed_commit` and `pr_url` are its); a job kept
   * before this was recorded pushed only its Work branch. */
  pushed_branch?: string;
  pr_url: string | null;
  /** Whether that branch reached its origin; a job kept before this was recorded pushed it when it
   * opened a pull request. */
  pushed?: boolean;
  /** The commit Atlas last pushed that branch at, which its next push leases on; a job kept before
   * this was recorded pushes it as a branch new to Atlas. */
  pushed_commit?: string | null;
  /** The files in its repository's `atlas-artifacts/` its turns' summaries named, in the order
   * they first did; none until its first turn ends. */
  named?: string[];
  end: CodingJobOnTheMac | null;
  told: boolean;
}

/** Builds the initial `job.json` record for a newly started local coding job. */
export function initialKept(
  params: CodingStartParams,
  relayUrl: string | null,
  side: SideCopy | null,
): Kept {
  return {
    job_id: params.job_id,
    agent: params.agent,
    repo: params.repo ?? null,
    work_branch: params.work_branch,
    title: params.title,
    draft: params.draft ?? false,
    brief: params.brief,
    relay_url: relayUrl,
    ...(params.relay?.wire && { relay_wire: params.relay.wire }),
    session: null,
    model: params.model ?? null,
    ...(params.harness && { harness: params.harness }),
    start: side?.base ?? null,
    starting_ref: params.starting_ref ?? null,
    ...(side && { project: side }),
    turns: 1,
    pr_url: null,
    end: null,
    told: false,
  };
}

/** The job record a `job.json` holds, given its text; null when it holds none. */
export function keptFrom(text: string): Kept | null {
  const kept = readJson(text);
  // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- written only by the jobs' `keep`
  return isRecord(kept) ? (kept as unknown as Kept) : null;
}

/** What Atlas last pushed of `branch` for the job: whether it did, the commit its next push
 * leases on and its pull request; none when Atlas last pushed another branch, or none yet and
 * `branch` isn't the Work branch. */
export function pushedOf(
  kept: Kept,
  branch: string,
): { pushed: boolean; commit: string | null; prUrl: string | null } | null {
  if ((kept.pushed_branch ?? kept.work_branch) !== branch) return null;
  return {
    pushed: kept.pushed === true,
    commit: kept.pushed_commit ?? null,
    prUrl: kept.pr_url,
  };
}

/** A turn's work as the engine sent it: what the coding agent is told, the files it's handed, and
 * how a follow-up reaches a working job. */
export interface Ask {
  prompt: string;
  attachments?: CodingAttachment[];
  mode?: MacReplyMode;
}

/** A turn's prompt as it is told: its words, and the images among its files, for OpenCode and
 * for the user's own coding agents. */
export interface Said {
  text: string;
  files: PromptFile[];
  shown: Shown[];
}

/** The user's own coding agent's live process: where its lines start in the job's events, the
 * messages it was told, the requests of its own answered, and how it is told more. */
export interface Session {
  from: number;
  told: number;
  answered: Set<string>;
  write(lines: Line[]): void;
}

/** What ends a job before its coding agent finished: the user's Stop, Atlas quitting, or its time
 * limit. */
export type Halt = "stopped" | "quit" | "overtime";

export const QUIT = `Atlas on this ${COMPUTER} quit while the job worked; what it did so far is in its folder.`;
export const BROKE = `The job stopped on this ${COMPUTER} because of a fault in Atlas; what it did so far is in its folder.`;
export const HALTS: Record<Halt, Pick<CodingJobOnTheMac, "state" | "error">> = {
  stopped: { state: "stopped", error: null },
  quit: { state: "failed", error: QUIT },
  overtime: {
    state: "failed",
    error:
      "It worked past its time limit of a day, so Atlas stopped it; what it did so far is in its folder.",
  },
};

export interface Live {
  /** The job's record, the one copy changed while it works. */
  kept: Kept;
  child: ChildProcess | null;
  served: { server: OpenCodeServer; session: string } | null;
  session: Session | null;
  /** More work, told once the coding agent is idle (or, for Atlas's coding agent, queued in
   * OpenCode once its server answers). */
  pending: Ask[];
  halted: Halt | null;
  /** Waiting its turn: this Mac already runs as many of its coding agent's jobs as it may. */
  waiting: boolean;
  interrupting: boolean;
  /** Atlas's coding agent's turn settled and its server is about to stop: a follow-up waits in
   * `pending` for the job's next turn rather than reach a server that won't run it. */
  ending: boolean;
  /** The follow-ups being told Atlas's coding agent's server now, settled or not. */
  telling: Promise<void>;
  done: Promise<void>;
}

/** A command line started in the job's box as a process group of its own. Its `output` and `log`
 * are files in the job's folder the box can't write by name: the app opens them, never through a
 * link, and the process writes only through what it was handed. */
export interface Spawned {
  kept: Kept;
  command: string;
  added: Record<string, string>;
  told?: boolean;
  output: string | null;
  log: string;
}

/** What a turn needs of the job's folder and box, which `jobs.ts` owns. */
export interface TurnPorts {
  folderOf(jobId: string): string;
  keep(kept: Kept): void;
  spawnBoxed(spawned: Spawned): Promise<ChildProcess>;
  /** The turn `kept.turns`'s prompt, written with its files put in the repository. */
  take(kept: Kept, ask: Ask): Said;
  /** Stops a turn's process group and everything it started. */
  stop(pid: number): Promise<void>;
  skills: string | undefined;
  /** Atlas's coding agent's model relay, with the token only memory holds. */
  relayOf(kept: Kept): CodingRelay | null;
  /** The user's saved secrets the job's start or follow-up named, only in memory. */
  secretsOf(jobId: string): Record<string, string> | undefined;
  /** Keeps Atlas's coding agent's messages as the job's events, one a line; none keeps what was
   * kept. */
  keepMessages(jobId: string, messages: Record<string, unknown>[]): void;
}

const LOG_TAIL = 600;

/** A failure the coding agent didn't explain carries the end of what it wrote besides, from
 * `logFrom` on. */
export function explained(outcome: Outcome, log: string, logFrom: number): Outcome {
  const wrote = readText(log).slice(logFrom).trim().slice(-LOG_TAIL);
  const unexplained = outcome.trouble === null || outcome.trouble === "not_installed";
  if (outcome.state !== "failed" || !unexplained || !wrote) return outcome;
  return { ...outcome, error: `${outcome.error ?? "It failed."} It wrote: ${wrote}` };
}

/** A file in the job's folder opened for a boxed process to add to: made if missing, never through
 * a link. */
export function appendingTo(path: string): number {
  const flags = constants.O_WRONLY | constants.O_APPEND | constants.O_CREAT | constants.O_NOFOLLOW;
  return openSync(path, flags, 0o600);
}

export function readText(path: string): string {
  try {
    return readFileSync(path, "utf8");
  } catch {
    return "";
  }
}

/** Resolves once the process has ended (or never started). */
export function closed(child: ChildProcess): Promise<void> {
  return new Promise((resolve) => {
    if (child.exitCode !== null || child.signalCode !== null) resolve();
    child.on("error", () => resolve());
    child.on("close", () => resolve());
  });
}

export function pause(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
