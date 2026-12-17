// Shared types and shell-quoting helper for Mac coding-job agent drivers.
import type {
  CodingHarnessSpec,
  CodingMcpBridge,
  CodingRelay,
  CodingTranscriptEntry,
  MacCodingTrouble,
} from "../../contract/generated";

export type CodingJobMode = "plan" | "build" | "auto";

export type Line = Record<string, unknown>;

/** A job's process, as its command line is built. Paths are real paths on this Mac. */
export interface SessionSpec {
  binary: string;
  repository: string;
  /** The JSON lines it prints are added to this file, anything else to `log`. */
  output: string;
  log: string;
  /** Its session (Claude Code's, named before the first turn) or thread to take up again. */
  session: string | null;
  resume: boolean;
  brief: string;
  /** Atlas's coding skills in the job's folder, as a plugin (`skills/<name>/SKILL.md`); none when
   * the app carries none. */
  skills: string | null;
  /** The model the user named; none leaves it the coding agent's own. */
  model: string | null;
  /** The job's metadata folder (`~/Atlas/coding-jobs/<id>`), separate from `repository` when
   * working in an in-place project folder. */
  jobFolder?: string;
  /** The ACP harness specification when `agent === "acp"`. */
  harness?: CodingHarnessSpec | null;
  /** Loopback model relay forwarded for Pi/ACP jobs when the engine provides one. */
  relay?: CodingRelay | null;
  /** Loopback Atlas Context MCP server forwarded for this job when the engine provides one. */
  mcp?: CodingMcpBridge | null;
  /** Interactive execution mode (`plan`, `build`, or `auto`). */
  mode?: CodingJobMode;
}

/** The job's process as it is run: its shell command line, which anyone listing processes can
 * read, and what is added to its environment, which they can't. */
export interface Turn {
  command: string;
  env: Record<string, string>;
}

/** An image a message shows the coding agent: where it is in the repository, its type and its
 * bytes (base64). */
export interface Shown {
  path: string;
  mediaType: string;
  data: string;
}

export interface Outcome {
  state: "done" | "failed" | "stopped";
  error: string | null;
  trouble: MacCodingTrouble | null;
  session: string | null;
  /** Its last words to the user: its summary of the turn. */
  summary: string;
}

export interface Program {
  name: string;
  command: string;
  /** A new session's id, for one that is named before its first turn. */
  newSession(): string | null;
  /** The job's process: its shell command line (sh), reading what it is told on its standard
   * input, and the environment it adds. */
  process(spec: SessionSpec): Turn;
  /** The lines the process is told first, before any message, once what it said (`said`) lets
   * them be told; null until then. */
  opening(spec: SessionSpec, said: Line[]): Line[] | null;
  /** The lines telling it `text` and `shown` now, the process having said `said`: a new turn when
   * it is idle, else a steer into the running one. `number` names this telling among the
   * process's. Null while it can't be told yet. */
  tell(
    said: Line[],
    number: number,
    text: string,
    shown: Shown[],
    model?: string | null,
  ): Line[] | null;
  /** The lines that stop its running turn, keeping its session; none when no turn runs. */
  interrupt(said: Line[], number: number): Line[];
  /** Its own requests not yet `answered`, each with the line answering it. */
  answers(said: Line[], answered: ReadonlySet<string>, mode?: CodingJobMode): [string, Line][];
  /** Whether every one of the `told` tellings was taken and no turn runs. */
  idle(said: Line[], told: number): boolean;
  /** How its last turn went, from what the process said; `stopped` when Atlas ended it. */
  outcome(said: Line[], stopped: boolean): Outcome;
  /** Whether a turn still running was already refused (its key or sign-in), so it can end now
   * rather than after the coding agent's own retries. */
  refused(said: Line[]): MacCodingTrouble | null;
  /** What the process said as the job's messages and steps, oldest first: each message it was
   * told as it took it, and what it said and ran (`transcript.ts`). */
  entries(said: Line[]): CodingTranscriptEntry[];
}

export function quoted(word: string): string {
  return `'${word.replace(/'/g, `'\\''`)}'`;
}
