// Coding jobs on this Mac (`coding.start`, `.reply`, `.stop`, `.status`, `.dump`, `.transcript`,
// `.remove`, `.pull_request`, `pull-request.ts`; a finished job's side copy goes once its Work
// branch is done, `clear-away.ts`):
// one long-running job each, in an Atlas folder of its own, `~/Atlas/coding-jobs/<job id>`, never in
// the user's own checkout. The repository is cloned into the folder's `repo` with the user's own
// GitHub sign-in onto the job's Work branch, from the ref its start names (`clone.ts`), or, for
// one of the user's Project folders, `repo` is a side copy of it on that branch (`side-copy.ts`);
// the coding agent (the user's Claude Code or Codex under their own sign-in, or Atlas's coding agent through
// the model relay, OpenCode's server of the job's own, `opencode.ts`; each takes its turns in
// `own-agent-turns.ts` or `atlas-agent-turns.ts`) works there, as one process group in the job's
// box (`box.ts`), which writes only its repository and state folder and sees none of the user's
// git or GitHub sign-ins; a follow-up reaches Atlas's coding agent at its next step (steer), after
// its reply (queue) or by stopping its turn (interrupt), and the user's own after their turn. Once
// done, the app pushes the branch it ended on (`ended-on.ts`) with the user's sign-in from a copy
// of its own (leased on the commit it last pushed there, so a rewritten branch goes, and any other
// branch only made or moved forward, so someone else's push is kept) and
// opens its pull request with the user's `gh` when that is signed in. Everything the app keeps of the job (its record, prompts,
// the coding agent's events and log, its transcript) is in the folder beside the repository, where
// the box writes nothing. Each turn's files go into the repository's `uploads/` and are named in
// its prompt (`uploads.ts`), and Atlas's coding skills are given the coding agent in the folder
// (`skills.ts`).
// How a turn ended is told to the engine over the device line, again after each hello until the
// engine says it heard it (`coding_job_heard`); a job Atlas quitting cut short is told as failed
// when Atlas starts again (docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md).
// One coding agent runs at most `MOST_RUNNING` jobs at once, as on the cloud computer: a run past
// that (a start, or a follow-up starting an ended job again) is taken and waits its turn
// (`waiting`), first come first served, and starts on its own once one of that agent's jobs ends;
// one stopped while it waits never starts.
import { spawn } from "node:child_process";
import { loginEnvironment } from "../login-environment";
import {
  closeSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  realpathSync,
  renameSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { basename, extname, join, relative } from "node:path";
import { pathToFileURL } from "node:url";
import type {
  CodingCommit,
  CodingJobOnTheMac,
  CodingRelay,
  CodingStartParams,
  CodingTranscriptEntry,
  MacCodingAgent,
} from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import type { DeviceHandlers } from "../device/asks";
import { DeviceRefused } from "../device/asks";
import { stopFamily } from "../mac-commands/family";
import { stopStrays, stopStraysNow } from "./strays";
import { served, tell } from "./atlas-agent-turns";
import {
  boxEnvironment,
  EXCLUDES,
  jobTemp,
  makeTemp,
  type ProjectGit,
  removeTemp,
  REPOSITORY,
  STATE,
  TempRefused,
} from "./box";
import { OpenCodeDown } from "./opencode";
import { relayAddress } from "./relay";
import { ownSession, saidSince, tellOwn } from "./own-agent-turns";
import { jsonLines, PROGRAMS, quoted } from "./programs";
import { commitsIn, type GitRead, progressIn } from "./progress";
import { collected, pushWorkBranch, workRange } from "./push";
import { clearDoneSideCopies, removeJob } from "./clear-away";
import { endedOn } from "./ended-on";
import { readPullRequest } from "./pull-request";
import { makeRepository } from "./clone";
import { chooseSideCopy, makeSideCopy, projectGit, publishSideCopy } from "./side-copy";
import { fromRepository, newest, openCodeEntries } from "./transcript";
import {
  type Ask,
  type Kept,
  type Live,
  readText,
  type Said,
  type Spawned,
  type Halt,
  type TurnPorts,
  appendingTo,
  pushedOf,
} from "./turn";
import { deliver, IMAGE_TYPES, NotHanded, told } from "./uploads";
import { foundBy, refuseWithoutGit, withoutGh } from "./user-tools";
import { computerWordOf } from "../../shared/computer-word";

const COMPUTER = computerWordOf(process.platform);

/** Where every job's folder is, from the home folder. */
export const CODING_JOBS_FOLDER = "Atlas/coding-jobs";

export interface CodingJobPorts {
  /** The home folder; jobs are made in `~/Atlas/coding-jobs`. */
  home: string;
  /** How the user's own shell runs a command line outside the box: zsh as a login shell, so their
   * PATH, git credential helper and sign-ins are there. */
  shell: (command: string) => { program: string; args: string[] };
  /** How a command line runs inside the job's box: a shell that reads none of the user's startup
   * files (which the box can't read, and where keys are often exported); `shell` unless given. */
  boxShell?: (command: string) => { program: string; args: string[] };
  env: Record<string, string | undefined>;
  /** Atlas's coding agent's program, installed on first use. */
  openCode(): Promise<string>;
  /** Where a repository is cloned from: GitHub, by its owner/name. */
  cloneUrl?: (repo: string) => string;
  /** The box a job's coding agent runs in (`box.ts`, `linux-box.ts`); none runs it unboxed, which
   * only a test does. */
  box?: JobBox;
  /** Whether a real path is off-limits to a job (`offLimitsOn`), Atlas's own folders and its coding
   * jobs' among them: no Project folder's job works there. */
  offLimits(real: string): boolean;
  /** Atlas's coding skills as the app carries them (`skills.ts`); none gives the job none. */
  skills?: string;
  /** Where the app keeps a job's Work branch while it pushes it, out of the job's box: Atlas's
   * own data, or `~/Atlas/coding-job-pushes`. */
  pushes?: string;
  /** Where jobs' temporary folders are made (`box.ts`, `jobTemp`), where it really is:
   * /tmp unless given. */
  temps?: string;
  /** Stops a turn's process group and everything it started. */
  stop?: (pid: number) => Promise<void>;
  /** The engine's address this app reaches (client.json's `server_url`), which a model relay
   * named by its path alone is read against (`relayAddress`). */
  engine?: () => string | null;
  /** Tells the engine how a job's turn ended. */
  ended(job: CodingJobOnTheMac): void;
}

export interface JobBox {
  /** The program a command line of the job runs inside, with its arguments before the shell's
   * program, for the job's folder, its own temporary folder (`jobTemp`), the Project folder it
   * works a side copy of and the PATH its commands get; or why this computer can't make it (no
   * sandbox-exec, no bubblewrap), which ends the job. */
  around(job: {
    folder: string;
    agent: MacCodingAgent;
    temp: string;
    project: ProjectGit | null;
    path: string | undefined;
  }): { program: string; args: string[] } | { refused: string };
  /** Whether stopping the box's own process ends everything the job started in it (Linux's pid
   * namespace), so nothing it started strays outside its process group (`strays.ts`). */
  holdsAll: boolean;
}

/** The job's box couldn't be made, for the reason it gives. */
class BoxRefused extends Error {}

export interface MacCodingJobs {
  handlers: Pick<
    DeviceHandlers,
    | "coding.start"
    | "coding.reply"
    | "coding.stop"
    | "coding.status"
    | "coding.dump"
    | "coding.transcript"
    | "coding.remove"
    | "coding.pull_request"
  >;
  /** The ends the engine hasn't said it heard, told again (after each hello). */
  tellAgain(): void;
  /** The engine heard how the job ended. */
  heard(jobId: string): void;
  /** Whether a job is working. */
  busy(): boolean;
  /** Kills every job's coding agent and what it left working before returning: Atlas quitting. */
  stopAll(): void;
  /** Clears away the side copy of each finished job whose Work branch is done (`clear-away.ts`);
   * one that fails is logged and tried again the next time. */
  clearAway(): Promise<void>;
}

const QUIT = `Atlas on this ${COMPUTER} quit while the job worked; what it did so far is in its folder.`;
const BROKE = `The job stopped on this ${COMPUTER} because of a fault in Atlas; what it did so far is in its folder.`;
const ATLAS_NAME = "Atlas's coding agent";
/** The engine's time limit for one run of a job (atlas/tools/coding_job_views.py, LONGEST_JOB). */
const LONGEST_MS = 24 * 60 * 60 * 1000;
/** The jobs one coding agent runs at once, as on the cloud computer
 * (cloud_computer/cloud_computer/coding_receipts.py, MOST_RUNNING). */
const MOST_RUNNING = 2;
/** How a job ends when something ends it before its coding agent finished. */
const HALTS: Record<Halt, Pick<CodingJobOnTheMac, "state" | "error">> = {
  stopped: { state: "stopped", error: null },
  quit: { state: "failed", error: QUIT },
  overtime: {
    state: "failed",
    error:
      "It worked past its time limit of a day, so Atlas stopped it; what it did so far is in its folder.",
  },
};

export function macCodingJobs(ports: CodingJobPorts): MacCodingJobs {
  const root = join(ports.home, CODING_JOBS_FOLDER);
  const live = new Map<string, Live>();
  // The jobs waiting their turn, oldest first, each let in by `go`.
  const queue: { state: Live; go: () => void }[] = [];
  const runningOf = (agent: MacCodingAgent) =>
    [...live.values()].filter((each) => each.kept.agent === agent && !each.waiting).length;
  /** Lets the oldest waiting jobs of each coding agent take their turn while it has room. */
  const letIn = () => {
    for (const each of [...queue]) {
      if (runningOf(each.state.kept.agent) >= MOST_RUNNING) continue;
      queue.splice(queue.indexOf(each), 1);
      each.state.waiting = false;
      each.go();
    }
  };
  /** Takes a waiting job out of the queue, sent on to end at once (its `halted` set). */
  const release = (state: Live) => {
    const at = queue.findIndex((each) => each.state === state);
    if (at < 0) return;
    const [each] = queue.splice(at, 1);
    each?.go();
  };
  // Each job's model relay token, only in the app's memory, added to each of its coding agent's
  // model calls by the forwarder (`relay.ts`): a job Atlas quitting cut short ends failed, and a
  // follow-up brings a fresh token, which its running coding agent's next call carries.
  const tokens = new Map<string, string>();
  const relayOf = (kept: Kept): CodingRelay | null => {
    const token = tokens.get(kept.job_id);
    const base = kept.relay_url && relayAddress(kept.relay_url, ports.engine?.() ?? null);
    return base && token ? { base_url: base, token, wire: kept.relay_wire ?? "responses" } : null;
  };
  const relayed = (jobId: string, relay: CodingRelay | null | undefined) => {
    if (relay) tokens.set(jobId, relay.token);
    return relay?.base_url;
  };
  // The user's saved secrets each job's start or follow-up named, by name, only in memory and only
  // in Atlas's coding agent's environment: never written or logged.
  const secrets = new Map<string, Record<string, string>>();
  const named = (jobId: string, given: Record<string, string> | undefined) => {
    if (given && Object.keys(given).length > 0) secrets.set(jobId, given);
  };
  const stop = ports.stop ?? stopFamily;
  const cloneUrl = ports.cloneUrl ?? ((repo: string) => `https://github.com/${repo}.git`);
  const pushes = ports.pushes ?? join(ports.home, "Atlas", "coding-job-pushes");
  const env = { ...ports.env, GIT_TERMINAL_PROMPT: "0", GH_PROMPT_DISABLED: "1" };

  const folderOf = (jobId: string) => join(root, jobId);
  const tempOf = (jobId: string) => jobTemp(jobId, ports.temps);
  /** Where the job's folder really is, as the Mac names a process's working folder. */
  const realFolderOf = (jobId: string) => {
    try {
      return realpathSync(folderOf(jobId));
    } catch {
      return folderOf(jobId);
    }
  };
  /** Where a job's processes work, as the Mac names them: its folder and its temporary folder. */
  const placesOf = (jobId: string) => [realFolderOf(jobId), tempOf(jobId)];
  const shown = (path: string) => `~/${relative(ports.home, path)}`;
  const read = (jobId: string): Kept | null => {
    const kept = readJson(readText(join(folderOf(jobId), "job.json")));
    // eslint-disable-next-line @typescript-eslint/no-unsafe-type-assertion -- written only by `keep` below
    return isRecord(kept) ? (kept as unknown as Kept) : null;
  };
  const keep = (kept: Kept) => {
    const file = join(folderOf(kept.job_id), "job.json");
    writeFileSync(`${file}.new`, JSON.stringify(kept, null, 2), { mode: 0o600 });
    renameSync(`${file}.new`, file);
  };
  const nameOf = (agent: MacCodingAgent) => (agent === "atlas" ? ATLAS_NAME : PROGRAMS[agent].name);

  /** Runs a command line in the user's shell, its output and errors together. */
  const run = (command: string, cwd: string) => collected(ports.shell(command), cwd, env);

  /** A command line in the box's shell inside the job's box, as the job's coding agent runs, its
   * commands getting `path`. */
  const boxedCommand = (kept: Kept, command: string, path: string | undefined) => {
    const shell = (ports.boxShell ?? ports.shell)(command);
    const boxed = ports.box?.around({
      folder: folderOf(kept.job_id),
      agent: kept.agent,
      temp: tempOf(kept.job_id),
      project: projectGit(kept.project),
      path,
    });
    if (!boxed) return shell;
    if ("refused" in boxed) throw new BoxRefused(boxed.refused);
    return { program: boxed.program, args: [...boxed.args, shell.program, ...shell.args] };
  };
  /** Ends what the job left working outside its process group, unless its box ended it already. */
  const stopStraysOf = (jobId: string) =>
    ports.box?.holdsAll ? Promise.resolve() : stopStrays(placesOf(jobId));

  // The user's environment as their login shell sets it up, read once outside the box: the box's
  // own shell reads no startup file, so their PATH comes from here.
  let login: Promise<Record<string, string | undefined>> | null = null;
  /** What every command in the job's box starts with, `added` on top (`boxEnvironment`). */
  const boxEnvOf = async (kept: Kept, added: Record<string, string> = {}) => {
    login ??= loginEnvironment(ports.shell, env, ports.home);
    const places = {
      state: join(folderOf(kept.job_id), STATE),
      temp: tempOf(kept.job_id),
      excludes: join(folderOf(kept.job_id), EXCLUDES),
    };
    return { ...boxEnvironment(await login, kept.agent, places, kept.identity ?? null), ...added };
  };

  /** git on the job's repository in the job's box (`progress.ts`). */
  const readerOf =
    (kept: Kept): GitRead =>
    async (gitArgs) => {
      const environment = await boxEnvOf(kept);
      return collected(
        boxedCommand(kept, `git ${gitArgs}`, environment.PATH),
        join(folderOf(kept.job_id), REPOSITORY),
        environment,
      );
    };
  const progressOf = (kept: Kept, summary: string | null) =>
    progressIn(readerOf(kept), join(folderOf(kept.job_id), REPOSITORY), kept.start, summary, shown);

  const report = async (kept: Kept, restarted = false): Promise<CodingJobOnTheMac> => {
    if (kept.end && !live.has(kept.job_id)) return { ...kept.end, restarted };
    const folder = shown(folderOf(kept.job_id));
    if (live.get(kept.job_id)?.waiting) {
      return { job_id: kept.job_id, state: "waiting", folder, restarted };
    }
    return {
      job_id: kept.job_id,
      state: "working",
      folder,
      restarted,
      ...(await progressOf(kept, null)),
    };
  };

  const finish = (kept: Kept, end: Omit<CodingJobOnTheMac, "job_id" | "folder">, tell = true) => {
    const folder = folderOf(kept.job_id);
    const transcript = join(folder, "transcript.jsonl");
    const events = join(folder, "events.jsonl");
    if (existsSync(events)) copyFileSync(events, transcript);
    kept.end = {
      job_id: kept.job_id,
      folder: shown(folder),
      branch: kept.branch ?? kept.work_branch,
      transcript: existsSync(transcript) ? shown(transcript) : null,
      ...end,
    };
    kept.told = false;
    keep(kept);
    live.delete(kept.job_id);
    tokens.delete(kept.job_id);
    secrets.delete(kept.job_id);
    if (tell) ports.ended(kept.end);
    letIn();
  };

  /** Keeps Atlas's coding agent's messages as the job's events, one a line; none keeps what was
   * kept. */
  const keepMessages = (jobId: string, messages: Record<string, unknown>[]) => {
    if (messages.length === 0) return;
    const lines = messages.map((message) => JSON.stringify(message)).join("\n");
    writeFileSync(join(folderOf(jobId), "events.jsonl"), `${lines}\n`, { mode: 0o600 });
  };

  /** Make the job's repository on its Work branch, and read who its commits are by while the job
   * hasn't run: the user's git names them, which the box's git can't read (`boxEnvironment`). */
  const prepare = async (kept: Kept): Promise<string | null> => {
    const repository = join(folderOf(kept.job_id), REPOSITORY);
    mkdirSync(join(folderOf(kept.job_id), STATE), { recursive: true, mode: 0o700 });
    const problem = kept.project
      ? await makeSideCopy(
          run,
          kept.project,
          { ended: kept.branch, work: kept.work_branch },
          repository,
        )
      : existsSync(join(repository, ".git"))
        ? null
        : await makeRepository(run, folderOf(kept.job_id), kept, cloneUrl);
    if (problem) return problem;
    if (kept.identity === undefined) {
      const [name, email] = await Promise.all(
        ["user.name", "user.email"].map(async (setting) =>
          (await run(`git config --get ${setting}`, repository)).output.trim(),
        ),
      );
      kept.identity = name && email ? { name, email } : null;
    }
    keep(kept);
    return null;
  };

  const binaryOf = async (agent: MacCodingAgent): Promise<string | null> =>
    agent === "atlas" ? ports.openCode() : foundBy(run, ports.home, PROGRAMS[agent].command);

  const spawnBoxed = async ({ kept, command, added, told = false, output, log }: Spawned) => {
    const environment = await boxEnvOf(kept, added);
    const { program, args } = boxedCommand(kept, command, environment.PATH);
    makeTemp(tempOf(kept.job_id));
    const printed = output === null ? null : appendingTo(output);
    const errors = appendingTo(log);
    try {
      return spawn(program, args, {
        cwd: folderOf(kept.job_id),
        env: environment,
        detached: true,
        stdio: [told ? "pipe" : "ignore", printed ?? "ignore", errors],
        windowsHide: true,
      });
    } finally {
      for (const fd of [printed, errors]) if (fd !== null) closeSync(fd);
    }
  };

  // A side copy's commits are read from its project's own git folder, as its push takes them,
  // whatever the job made of the side copy's `.git` file.
  const commitsOf = (kept: Kept, branch: string) => {
    const from = kept.project ? `--git-dir=${quoted(kept.project.common)} ` : "";
    const read: GitRead = (gitArgs) => readerOf(kept)(from + gitArgs);
    return commitsIn(read, workRange(kept.start, branch));
  };

  /** Push the branch the job ended on and open (or keep) its pull request with the user's
   * sign-ins (`push.ts`), saying for a side copy how many of the user's own commits went too. A
   * branch other than the one Atlas pushed last gets a pull request of its own. */
  const publish = async (
    kept: Kept,
    branch: string,
    commits: CodingCommit[],
    summary: string,
  ): Promise<Pick<CodingJobOnTheMac, "pr_url" | "not_pushed" | "pushed_users_commits">> => {
    const { project, repo } = kept;
    if (!repo && !project) return { pr_url: null, not_pushed: null };
    if (commits.length === 0) {
      return {
        pr_url: null,
        not_pushed: `It made no commits on ${branch}, so nothing was pushed and no pull request opened.`,
      };
    }
    const before = pushedOf(kept, branch);
    const work = {
      jobId: kept.job_id,
      branch,
      start: kept.start,
      lastPushed: before?.commit ?? null,
      title: kept.title,
      draft: kept.draft,
      prUrl: before?.prUrl ?? null,
    };
    const repository = join(folderOf(kept.job_id), REPOSITORY);
    const to = { url: cloneUrl(repo ?? ""), pr: repo ? { repo, into: kept.into ?? null } : null };
    const { pushed, ...said } = project
      ? await publishSideCopy(run, pushes, project, work, summary)
      : await pushWorkBranch(run, pushes, { ...work, repository, to }, summary);
    if (pushed !== null) {
      kept.pushed_branch = branch;
      kept.pushed = true;
      kept.pushed_commit = pushed;
      kept.pr_url = said.pr_url ?? work.prUrl;
    }
    return said;
  };

  /** The turn `kept.turns`'s prompt, written with its files put in the repository; what it says,
   * and its images for OpenCode. */
  const take = (kept: Kept, ask: Ask): Said => {
    const repository = join(folderOf(kept.job_id), REPOSITORY);
    const attached = ask.attachments ?? [];
    const handed = deliver(repository, join(folderOf(kept.job_id), EXCLUDES), attached);
    const text = told(ask.prompt, handed);
    writeFileSync(join(folderOf(kept.job_id), `turn-${kept.turns}.txt`), text, { mode: 0o600 });
    keep(kept);
    const shown = handed.flatMap((each, at) => {
      const mediaType = IMAGE_TYPES[extname(each.path).toLowerCase()];
      const data = attached[at]?.data;
      return each.image && mediaType && data
        ? [{ path: join(repository, each.path), mediaType, data }]
        : [];
    });
    return {
      text,
      files: shown.map((each) => ({
        uri: pathToFileURL(each.path).href,
        name: basename(each.path),
      })),
      shown,
    };
  };

  const turns: TurnPorts = {
    folderOf,
    keep,
    spawnBoxed,
    take,
    stop,
    skills: ports.skills,
    relayOf,
    secretsOf: (jobId) => secrets.get(jobId),
    keepMessages,
  };

  /** The job's work, from its first ask or a follow-up, until it ends with no more work queued. */
  const work = async (kept: Kept, state: Live, first: Ask) => {
    const problem = await prepare(kept).catch((error: unknown) => String(error));
    if (problem) return finish(kept, { state: "failed", error: problem });
    let binary: string | null;
    try {
      binary = await binaryOf(kept.agent);
    } catch (error) {
      console.warn(`[coding-jobs] ${kept.job_id}: installing OpenCode failed: ${String(error)}`);
      return finish(kept, {
        state: "failed",
        error: `Atlas's coding agent couldn't be installed on this ${COMPUTER}. Check that it's online and try again.`,
      });
    }
    if (!binary) {
      return finish(kept, {
        state: "failed",
        trouble: "not_installed",
        error: `${nameOf(kept.agent)} isn't installed on this ${COMPUTER}.`,
      });
    }
    // A follow-up told while a turn closes waits in `pending`: it takes one more turn before the
    // job ends, checked last with nothing awaited between that and the end, so none is lost.
    for (let ask = first; ;) {
      const outcome =
        kept.agent === "atlas"
          ? await served(turns, kept, state, binary, take(kept, ask))
          : await ownSession(turns, kept, kept.agent, state, binary, ask);
      // What its turn left working outside its process group ends with the turn.
      await stopStraysOf(kept.job_id);
      kept.branch = await endedOn(run, kept, folderOf(kept.job_id));
      const commits = await commitsOf(kept, kept.branch);
      const ended = state.halted === null ? outcome : { ...outcome, ...HALTS[state.halted] };
      const progress = await progressOf(kept, outcome.summary);
      const published =
        ended.state === "done" && state.pending.length === 0
          ? await publish(kept, kept.branch, commits, outcome.summary)
          : {};
      const next = state.halted === null ? state.pending.shift() : undefined;
      if (next === undefined) {
        return finish(kept, {
          state: ended.state,
          error: ended.error,
          trouble: outcome.trouble,
          summary: outcome.summary,
          commits,
          ...progress,
          ...published,
        });
      }
      kept.turns += 1;
      ask = next;
    }
  };

  /** Runs the job's work from `first` once its turn comes; one halted while it waits ends as its
   * halt says, never starting. */
  const begin = (kept: Kept, first: Ask) => {
    const waiting =
      runningOf(kept.agent) >= MOST_RUNNING ||
      queue.some((each) => each.state.kept.agent === kept.agent);
    const state: Live = {
      kept,
      child: null,
      served: null,
      session: null,
      pending: [],
      halted: null,
      waiting,
      interrupting: false,
      ending: false,
      telling: Promise.resolve(),
      done: Promise.resolve(),
    };
    live.set(kept.job_id, state);
    const turn = waiting ? new Promise<void>((go) => queue.push({ state, go })) : Promise.resolve();
    const limit = setTimeout(() => void halt(state, "overtime"), LONGEST_MS);
    state.done = turn
      .then(() =>
        state.halted === null
          ? work(kept, state, first)
          : finish(kept, { ...HALTS[state.halted], summary: "", commits: [] }),
      )
      .catch((error: unknown) => {
        if (
          error instanceof NotHanded ||
          error instanceof TempRefused ||
          error instanceof BoxRefused
        )
          return finish(kept, { state: "failed", error: error.message });
        console.warn(`[coding-jobs] ${kept.job_id} broke: ${String(error)}`);
        finish(kept, { state: "failed", error: BROKE });
      })
      .finally(() => clearTimeout(limit));
    return state;
  };

  /** Ends a working job before its coding agent finished, for `why`: Atlas's coding agent's turn
   * interrupted and its messages kept before its server stops, then its process group and what
   * it left working stopped; resolves once it has ended. */
  const halt = async (state: Live, why: Halt) => {
    state.halted ??= why;
    release(state);
    const served = state.served;
    if (served !== null) {
      await served.server.interrupt(served.session).catch(() => undefined);
      keepMessages(state.kept.job_id, await served.server.messages(served.session).catch(() => []));
    }
    if (state.child?.pid !== undefined) await stop(state.child.pid);
    await stopStraysOf(state.kept.job_id);
    await state.done;
  };

  const found = (jobId: string): Kept => {
    const kept = live.get(jobId)?.kept ?? read(jobId);
    if (!kept)
      throw new DeviceRefused("not_found", `This ${COMPUTER} has no coding job with that id.`);
    return kept;
  };

  // The pass clearing away finished jobs' side copies, while one runs: never two at once.
  let clearing: Promise<void> | null = null;
  // A job whose record has no end was cut short by Atlas quitting: told as failed.
  if (existsSync(root)) {
    for (const name of readdirSync(root)) {
      const kept = read(name);
      if (kept && !kept.end) finish(kept, { state: "failed", error: QUIT }, false);
    }
  }

  return {
    handlers: {
      "coding.start": async (params: CodingStartParams) => {
        const already = live.get(params.job_id)?.kept ?? read(params.job_id);
        if (already) return report(already);
        const boxed = ports.box?.around({
          folder: folderOf(params.job_id),
          agent: params.agent,
          temp: tempOf(params.job_id),
          project: null,
          path: undefined,
        });
        if (boxed && "refused" in boxed) throw new DeviceRefused("failed", boxed.refused);
        if (params.agent !== "atlas" && !(await binaryOf(params.agent))) {
          const name = nameOf(params.agent);
          throw new DeviceRefused(
            "not_found",
            `${name} isn't installed on this ${COMPUTER}: Atlas runs the user's own ${name} there and never installs it.`,
          );
        }
        await refuseWithoutGit(run, ports.home);
        const side = await chooseSideCopy(
          { home: ports.home, run, offLimits: ports.offLimits, jobs: root },
          params,
        );
        const noGh = await withoutGh(run, ports.home, params.repo ?? null, side);
        mkdirSync(folderOf(params.job_id), { recursive: true, mode: 0o700 });
        const kept: Kept = {
          job_id: params.job_id,
          agent: params.agent,
          repo: params.repo ?? null,
          work_branch: params.work_branch,
          title: params.title,
          draft: params.draft ?? false,
          brief: params.brief,
          relay_url: relayed(params.job_id, params.relay) ?? null,
          ...(params.relay?.wire && { relay_wire: params.relay.wire }),
          session: null,
          model: params.model ?? null,
          start: side?.base ?? null,
          starting_ref: params.starting_ref ?? null,
          ...(side && { project: side }),
          turns: 1,
          pr_url: null,
          end: null,
          told: false,
        };
        keep(kept);
        named(params.job_id, params.secrets);
        begin(kept, { prompt: params.prompt, attachments: params.attachments ?? [] });
        const started = await report(kept);
        return noGh ? { ...started, not_pushed: noGh } : started;
      },
      "coding.reply": async ({
        job_id,
        prompt,
        mode = "queue",
        relay,
        attachments,
        secrets: given,
      }) => {
        const kept = found(job_id);
        kept.relay_url = relayed(job_id, relay) ?? kept.relay_url;
        if (relay?.wire) kept.relay_wire = relay.wire;
        named(job_id, given);
        const ask: Ask = { prompt, attachments: attachments ?? [], mode };
        const state = live.get(job_id);
        if (state?.halted) {
          throw new DeviceRefused(
            "failed",
            "The job is being stopped, so it didn't take the follow-up. Once it has stopped, a follow-up starts it again.",
          );
        }
        if (state && kept.agent === "atlas") {
          try {
            await tell(turns, kept, state, ask, mode);
          } catch (down) {
            if (!(down instanceof OpenCodeDown)) throw down;
            console.warn(`[coding-jobs] ${job_id}: a follow-up wasn't taken: ${down.message}`);
            throw new DeviceRefused(
              "failed",
              `Atlas's coding agent on this ${COMPUTER} didn't take the follow-up. Try again in a moment.`,
            );
          }
          keep(kept);
          return report(kept);
        }
        if (state) {
          // The user's own coding agent's live process: a steer is told at once, reaching its
          // running turn at its next step; an interrupt stops that turn, the session kept, and is
          // told next; a queued follow-up waits until it is idle.
          const session = state.session;
          const said = session ? saidSince(turns, kept, session.from) : [];
          if (mode === "interrupt") {
            state.pending.unshift(ask);
            if (session && kept.agent !== "atlas") {
              session.write(PROGRAMS[kept.agent].interrupt(said, session.told + 1));
            }
          } else if (mode === "steer" && session && session.told > 0) {
            if (!tellOwn(turns, kept, session, said, ask)) state.pending.unshift(ask);
          } else {
            state.pending.push(ask);
          }
          keep(kept);
          return report(kept);
        }
        // Its turn ended: the follow-up starts it again, and its last end is told no more.
        kept.turns += 1;
        kept.end = null;
        kept.told = true;
        keep(kept);
        begin(kept, ask);
        return report(kept, true);
      },
      "coding.stop": async ({ job_id }) => {
        found(job_id);
        const state = live.get(job_id);
        if (state) await halt(state, "stopped");
        return report(found(job_id));
      },
      // How it stands now: while it works, its change counts and every artifact saved so far.
      "coding.status": async ({ job_id }) => report(found(job_id)),
      "coding.dump": async ({ job_id }) => {
        found(job_id);
        const folder = folderOf(job_id);
        const transcript = join(folder, "transcript.jsonl");
        const events = join(folder, "events.jsonl");
        const served = live.get(job_id)?.served;
        if (served) {
          keepMessages(job_id, await served.server.messages(served.session).catch(() => []));
        }
        if (existsSync(events)) copyFileSync(events, transcript);
        else writeFileSync(transcript, "");
        return { path: shown(transcript), bytes: statSync(transcript).size };
      },
      // Its messages and steps for its view: Atlas's coding agent's read from OpenCode while its
      // server answers, else as last kept; the user's own coding agent's from its events. Each
      // step's paths are the repository's own, never the job's folder.
      "coding.transcript": async ({ job_id }) => {
        const kept = found(job_id);
        const events = jsonLines(readText(join(folderOf(job_id), "events.jsonl")));
        const read = (entries: CodingTranscriptEntry[]) => ({
          job_id,
          ...newest(fromRepository(entries, join(folderOf(job_id), REPOSITORY))),
        });
        if (kept.agent !== "atlas") return read(PROGRAMS[kept.agent].entries(events));
        const served = live.get(job_id)?.served;
        const messages = served
          ? await served.server.messages(served.session).catch(() => events)
          : events;
        return read(openCodeEntries(messages));
      },
      // Deleted, its temporary folder with it: a job still working stopped first.
      "coding.remove": async ({ job_id }) => {
        const state = live.get(job_id);
        if (state) await halt(state, "stopped");
        const removed = await removeJob(run, root, job_id, read(job_id)?.project);
        removeTemp(tempOf(job_id));
        return { job_id, removed };
      },
      "coding.pull_request": async ({ job_id }) =>
        readPullRequest(run, job_id, found(job_id).pr_url, pushes),
    },
    tellAgain: () => {
      if (!existsSync(root)) return;
      for (const name of readdirSync(root)) {
        const kept = read(name);
        if (kept?.end && !kept.told && !live.has(name)) ports.ended(kept.end);
      }
    },
    heard: (jobId) => {
      const kept = read(jobId);
      if (kept?.end && !kept.told) keep({ ...kept, told: true });
    },
    busy: () => live.size > 0,
    stopAll: () => {
      for (const state of live.values()) {
        state.halted ??= "quit";
        const pid = state.child?.pid;
        for (const target of pid === undefined ? [] : [-pid, pid]) {
          try {
            process.kill(target, "SIGKILL");
          } catch {
            // Already gone.
          }
        }
        if (!ports.box?.holdsAll) stopStraysNow(placesOf(state.kept.job_id));
      }
    },
    clearAway: () => {
      const working = (jobId: string) => live.has(jobId);
      clearing ??= clearDoneSideCopies({ jobs: root, read, working, run, temp: tempOf }).finally(
        () => {
          clearing = null;
        },
      );
      return clearing;
    },
  };
}
