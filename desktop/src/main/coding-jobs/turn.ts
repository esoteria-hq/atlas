// A coding job's turn on this Mac, as `jobs.ts` and the two ways a turn runs share it.
import type { ChildProcess } from "node:child_process";
import { constants, openSync, readFileSync } from "node:fs";
import type {
  CodingAttachment,
  CodingChangesOnTheMac,
  CodingHarnessSpec,
  CodingJobOnTheMac,
  CodingMcpBridge,
  CodingPendingPermission,
  CodingProgressOnTheMac,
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
import type { CodingJobMode, Line, Outcome, Shown } from "./programs";
import type { SideCopy, TurnLocks } from "./side-copy";

type CodingWorkspaceMode = "worktree" | "direct";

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
  relay_wire: CodingWire;
  session: string | null;
  /** Whether its session was taken, so a later process takes it up again; a job kept before this
   * was recorded has taken it once it took a second turn. */
  resumable: boolean;
  /** The model the user named for their own coding agent; none leaves it the agent's own. */
  model: string | null;
  /** Custom ACP harness specification when `agent === "acp"`. */
  harness: CodingHarnessSpec | null;
  /** Execution mode: `plan` (read-only), `build` (interactive approvals), or `auto`. */
  mode: CodingJobMode;
  /** Whether the job runs in an isolated git worktree (`worktree`) or in-place in the project
   * folder (`direct`). */
  workspace_mode: CodingWorkspaceMode;
  /** Pinned skill names requested for this job. */
  skills: string[];
  /** Atlas Context MCP endpoint URL (token is kept only in memory). */
  mcp_url: string | null;
  /** The commit it started from; none in a new repository. */
  start: string | null;
  /** The branch, tag or commit its start named to start from; none for where its repository or
   * project is. */
  starting_ref: string | null;
  /** The branch a clone's pull request goes into, read once it was cloned: the starting ref's
   * branch; none for the default branch. */
  into: string | null;
  /** The user's Project folder it works a side copy of; none for a clone or a new repository. */
  project: SideCopy | null;
  /** Who its commits are by, read once its repository was made; absent until read, or null when
   * git has none (when absent, git reads identity from the repository settings). */
  identity?: Identity | null;
  /** Turns taken, each with its prompt in `turn-<n>.txt`. */
  turns: number;
  /** The ref locks in its project's git folder as its running turn started, kept here, where its
   * box can't write, so the ones the turn left are removed as it ends, or as Atlas starts again
   * when Atlas quit while it ran; none while no turn runs. */
  turn_locks: TurnLocks | null;
  /** The branch its copy was on as its last turn ended (`ended-on.ts`), which Atlas pushes and a
   * cleared-away side copy is made on again; null until a turn ended (then the Work branch). */
  branch: string | null;
  /** The branch Atlas last pushed (`pushed`, `pushed_commit` and `pr_url` are its); null until a
   * push (falls back to the Work branch when null). */
  pushed_branch: string | null;
  pr_url: string | null;
  /** Whether that branch reached its origin (or a pull request is already recorded). */
  pushed: boolean;
  /** The commit Atlas last pushed that branch at, which its next push leases on; null pushes it as
   * a branch new to Atlas. */
  pushed_commit: string | null;
  /** The files in its repository's `atlas-artifacts/` its turns' summaries named, in the order
   * they first did; empty until its first turn ends. */
  named: string[];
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
    relay_wire: params.relay?.wire ?? "responses",
    session: null,
    resumable: false,
    model: params.model ?? null,
    harness: params.harness ?? null,
    mode: params.mode ?? "auto",
    workspace_mode: params.workspace_mode ?? "worktree",
    skills: Array.isArray(params.skills)
      ? params.skills.filter((s) => typeof s === "string" && s.trim().length > 0)
      : [],
    mcp_url: params.mcp?.url ?? null,
    start: side?.base ?? null,
    starting_ref: params.starting_ref ?? null,
    into: null,
    project: side,
    turns: 1,
    turn_locks: null,
    branch: null,
    pushed_branch: null,
    pr_url: null,
    pushed: false,
    pushed_commit: null,
    named: [],
    end: null,
    told: false,
  };
}

/** The job record a `job.json` holds, given its text; null when it holds none. Normalizes fields
 * added after older `job.json` records were written. */
export function keptFrom(text: string): Kept | null {
  const raw = readJson(text);
  if (!isRecord(raw)) return null;
  // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- written only by the jobs' `keep`
  const stored = raw as unknown as Partial<Kept> &
    Pick<
      Kept,
      | "job_id"
      | "agent"
      | "repo"
      | "work_branch"
      | "title"
      | "draft"
      | "brief"
      | "relay_url"
      | "session"
      | "start"
      | "turns"
      | "pr_url"
      | "end"
      | "told"
    >;
  return {
    ...stored,
    relay_wire: stored.relay_wire ?? "responses",
    resumable: stored.resumable ?? stored.turns > 1,
    model: stored.model ?? null,
    harness: stored.harness ?? null,
    mode:
      stored.mode === "plan" || stored.mode === "build" || stored.mode === "auto"
        ? stored.mode
        : "auto",
    workspace_mode: stored.workspace_mode === "direct" ? "direct" : "worktree",
    skills: Array.isArray(stored.skills)
      ? stored.skills.filter((s): s is string => typeof s === "string")
      : [],
    mcp_url: typeof stored.mcp_url === "string" ? stored.mcp_url : null,
    starting_ref: stored.starting_ref ?? null,
    into: stored.into ?? null,
    project: stored.project ?? null,
    turn_locks: stored.turn_locks ?? null,
    branch: stored.branch ?? null,
    pushed_branch: stored.pushed_branch ?? null,
    pushed: stored.pushed === true,
    pushed_commit: stored.pushed_commit ?? null,
    named: Array.isArray(stored.named) ? stored.named : [],
  };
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
    pushed: kept.pushed,
    commit: kept.pushed_commit,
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
  /** Active permission prompt waiting for user input in Build mode; null otherwise. */
  pendingPermission: CodingPendingPermission | null;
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
  repositoryOf(kept: Kept): string;
  home?: string;
  keep(kept: Kept): void;
  spawnBoxed(spawned: Spawned): Promise<ChildProcess>;
  /** The turn `kept.turns`'s prompt, written with its files put in the repository. */
  take(kept: Kept, ask: Ask): Said;
  /** Stops a turn's process group and everything it started. */
  stop(pid: number): Promise<void>;
  skills: string | undefined;
  /** Atlas's coding agent's model relay, with the token only memory holds. */
  relayOf(kept: Kept): CodingRelay | null;
  /** Atlas Context MCP bridge endpoint and bearer token, with the token only memory holds. */
  mcpOf?(kept: Kept): CodingMcpBridge | null;
  /** The user's saved secrets the job's start or follow-up named, only in memory. */
  secretsOf(jobId: string): Record<string, string> | undefined;
  /** Keeps Atlas's coding agent's messages as the job's events, one a line; none keeps what was
   * kept. */
  keepMessages(jobId: string, messages: Record<string, unknown>[]): void;
  /** Pushes live progress snapshots (entries, diff counts, pending permission) to the engine. */
  onProgress?: ((progress: CodingProgressOnTheMac) => void) | undefined;
  /** Computes current git change counts for a running job. */
  changesOf?: ((kept: Kept) => Promise<CodingChangesOnTheMac | null>) | undefined;
}

/** Prepends mode and pinned-skill instructions to a job's first turn prompt when configured. */
export function decorateFirstPrompt(
  prompt: string,
  mode: CodingJobMode,
  skills: readonly string[],
): string {
  const prefixes: string[] = [];
  if (mode === "plan") {
    prefixes.push(
      "Mode: Plan (read-only). Explore the repository and present a clear implementation plan before making any edits or running mutating commands. Do not modify files or commit changes.",
    );
  }
  const pinned = skills.map((s) => s.trim()).filter(Boolean);
  if (pinned.length > 0) {
    prefixes.push(
      `Pinned skills: explicitly load and follow each of these skills before acting: ${pinned.join(", ")}.`,
    );
  }
  return prefixes.length > 0 ? `${prefixes.join("\n\n")}\n\n${prompt}` : prompt;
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
