// The user's own coding agent (Claude Code or Codex, `programs.ts`) taking a coding job's turns on
// this Mac: its program in the job's box, told the first ask and every follow-up on its standard
// input, its lines read from the job's events until it is idle with nothing kept, ends, or its key
// or sign-in is refused.
import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { jsonLines, type Line, type Outcome, type OwnAgent, PROGRAMS } from "./programs";
import { REPOSITORY } from "./box";
import { giveSkills } from "./skills";
import {
  type Ask,
  closed,
  explained,
  type Kept,
  type Live,
  pause,
  type Session,
  type TurnPorts,
} from "./turn";

// How often a working turn's output is read for a refused key or sign-in.
const WATCH_MS = 1_000;

/** What the user's own coding agent's process said since it started, from the job's events. */
export function saidSince(ports: TurnPorts, kept: Kept, from: number): Line[] {
  return jsonLines(
    readBytes(join(ports.folderOf(kept.job_id), "events.jsonl"))
      .subarray(from)
      .toString(),
  );
}

/** The user's own coding agent's work on the job: its process (`ownProcess`), told the first ask
 * and every follow-up; one that ended on its own with follow-ups kept for it starts again on its
 * session to be told them, as a follow-up after the job's end does. */
export async function ownSession(
  ports: TurnPorts,
  kept: Kept,
  agent: OwnAgent,
  state: Live,
  binary: string,
  first: Ask,
): Promise<Outcome> {
  state.pending.unshift(first);
  for (;;) {
    const ran = await ownProcess(ports, kept, agent, state, binary);
    // Each start must take one more message, so a process that dies at once isn't started
    // forever; one refused or missing would be again.
    const again =
      ran.died && ran.told > 0 && ran.outcome.trouble === null && state.pending.length > 0;
    if (!again) return ran.outcome;
    // The next message told is a new turn of the job's, though the new process's first.
    kept.turns += 1;
  }
}

/** One process of the user's own coding agent's program in the job's box, told every follow-up
 * kept for it once it is idle (a steer is told at once, an interrupt stops its turn first),
 * until it is idle with nothing kept, its process ends, or its key or sign-in is refused; then
 * the process is stopped. How it went, whether it ended on its own, and how many messages it
 * took. */
async function ownProcess(
  ports: TurnPorts,
  kept: Kept,
  agent: OwnAgent,
  state: Live,
  binary: string,
): Promise<{ outcome: Outcome; died: boolean; told: number }> {
  const folder = ports.folderOf(kept.job_id);
  const program = PROGRAMS[agent];
  const output = join(folder, "events.jsonl");
  const log = join(folder, "agent.log");
  const from = existsSync(output) ? statSync(output).size : 0;
  const logFrom = existsSync(log) ? statSync(log).size : 0;
  const resume = kept.session !== null && (kept.resumable ?? kept.turns > 1);
  if (!resume) kept.session = program.newSession();
  ports.keep(kept);
  const spec = {
    binary,
    repository: join(folder, REPOSITORY),
    // Its lines and errors reach the job's events and log through the files the app opens for it
    // (`Spawned`).
    output: "/dev/stdout",
    log: "/dev/stderr",
    session: kept.session,
    resume,
    brief: kept.brief,
    skills: giveSkills(ports.skills, folder, agent),
    model: kept.model ?? null,
  };
  const { command, env: added } = program.process(spec);
  const child = await ports.spawnBoxed({ kept, command, added, told: true, output, log });
  state.child = child;
  let gone = false;
  const exited = closed(child).then(() => {
    gone = true;
  });
  // A process that ended takes no more lines: what it was told is in its events.
  child.stdin?.on("error", () => undefined);
  const session: Session = {
    from,
    told: 0,
    answered: new Set(),
    write: (lines) => {
      if (lines.length > 0 && !gone) {
        child.stdin?.write(lines.map((line) => `${JSON.stringify(line)}\n`).join(""));
      }
    },
  };
  state.session = session;
  let opened = false;
  let went: Outcome;
  let died = false;
  try {
    for (;;) {
      const over = gone || state.halted !== null;
      const said = saidSince(ports, kept, from);
      if (over) {
        died = state.halted === null;
        went = program.outcome(said, state.halted !== null);
        break;
      }
      // A key or sign-in refused while it still runs ends the job now, not after the coding
      // agent's own retries, as on the cloud computer (cloud_computer/own_agent_jobs.py).
      const refused = program.refused(said);
      if (refused !== null) {
        went = { ...program.outcome(said, true), state: "failed", trouble: refused };
        break;
      }
      const opening = opened ? null : program.opening(spec, said);
      if (opening !== null) {
        session.write(opening);
        opened = true;
      }
      for (const [asked, line] of program.answers(said, session.answered)) {
        session.write([line]);
        session.answered.add(asked);
      }
      if (program.idle(said, session.told)) {
        const next = state.pending[0];
        if (next !== undefined && tellOwn(ports, kept, session, said, next)) {
          state.pending.shift();
          continue;
        }
        went = program.outcome(said, false);
        break;
      }
      await pause(WATCH_MS);
    }
  } finally {
    state.session = null;
    if (!gone && child.pid !== undefined) await ports.stop(child.pid);
    await exited;
    // What still reads the process's input (Codex's command line feeds it on) sees its end.
    child.stdin?.end();
    state.child = null;
  }
  const outcome = explained(went, log, logFrom);
  if (outcome.session) kept.session = outcome.session;
  kept.resumable = (kept.resumable ?? false) || (session.told > 0 && kept.session !== null);
  ports.keep(kept);
  return { outcome, died, told: session.told };
}

/** Tells the user's own coding agent `ask` now, its files put in the repository first; whether
 * it could be told yet. */
export function tellOwn(
  ports: TurnPorts,
  kept: Kept,
  session: Session,
  said: Line[],
  ask: Ask,
): boolean {
  if (kept.agent === "atlas") return false;
  const program = PROGRAMS[kept.agent];
  // Codex takes nothing before its thread is open; nothing is handed over until it can be told.
  if (program.tell(said, session.told + 1, "", []) === null) return false;
  // The first ask's turn was counted when the job started or restarted.
  if (session.told > 0) kept.turns += 1;
  const { text, shown } = ports.take(kept, ask);
  session.told += 1;
  session.write(program.tell(said, session.told, text, shown) ?? []);
  return true;
}

function readBytes(path: string): Buffer {
  try {
    return readFileSync(path);
  } catch {
    return Buffer.alloc(0);
  }
}
