// Atlas's coding agent taking a coding job's turns on this Mac: OpenCode served in the job's box
// through the model relay (`opencode.ts`), told the turn's prompt and each follow-up in the job's
// session, and watched through its event stream until its turn settles.
import { randomBytes } from "node:crypto";
import { existsSync, statSync } from "node:fs";
import { createServer } from "node:net";
import { join } from "node:path";
import type { CodingRelay, MacReplyMode } from "../../contract/generated";
import { failure, lastWords, type News, OpenCodeDown, OpenCodeServer, serve } from "./opencode";
import type { Outcome } from "./programs";
import { forwardRelay } from "./relay";
import { REPOSITORY, STATE } from "./box";
import { giveSkills } from "./skills";
import {
  type Ask,
  closed,
  type Kept,
  type Live,
  pause,
  readText,
  type Said,
  type TurnPorts,
} from "./turn";
import { computerWordOf } from "../../shared/computer-word";

/** What the job's words call the computer it runs on (`computerWordOf`). */
const COMPUTER = computerWordOf(process.platform);

// How long Atlas's coding agent's server has to start answering, how long its event stream may be
// quiet before the server is checked on, and how long to wait again after it didn't answer.
const READY_MS = 60_000;
const QUIET_MS = 30_000;
const AGAIN_MS = 200;
// How much of what OpenCode wrote the app's log keeps when its server broke off a turn.
const LOG_TAIL = 600;
const STOPPED_WORKING = `Atlas's coding agent stopped working on this ${COMPUTER} before it finished; what it did so far is in the job's folder.`;

/** Atlas's coding agent's work on the job: OpenCode served in the job's box, told the turn's
 * prompt in the job's session of the `atlas` agent (and what waited for it to answer), watched
 * through its event stream until its turn settles with nothing waiting; then its messages kept
 * as the job's events and the server stopped. Its model calls go through a forwarder in the app,
 * which adds the newest relay token the engine sent (`relay.ts`). */
export async function served(
  ports: TurnPorts,
  kept: Kept,
  state: Live,
  binary: string,
  first: Said,
): Promise<Outcome> {
  if (!ports.relayOf(kept)) {
    return settledAs("failed", "Atlas's coding agent has no model relay token.", kept);
  }
  const forwarder = await forwardRelay(() => ports.relayOf(kept));
  try {
    return await servedThrough(ports, kept, state, binary, first, forwarder.relay);
  } finally {
    await forwarder.close();
  }
}

async function servedThrough(
  ports: TurnPorts,
  kept: Kept,
  state: Live,
  binary: string,
  first: Said,
  relay: CodingRelay,
): Promise<Outcome> {
  const folder = ports.folderOf(kept.job_id);
  const repository = join(folder, REPOSITORY);
  const log = join(folder, "agent.log");
  const logFrom = existsSync(log) ? statSync(log).size : 0;
  const port = await freePort();
  const password = randomBytes(24).toString("base64url");
  const { command, env: added } = serve({
    binary,
    repository,
    state: join(folder, STATE, "opencode"),
    // What it writes reaches the job's log through the file the app opens for it (`Spawned`).
    log: "/dev/stderr",
    port,
    relay,
    password,
    brief: kept.brief,
    skills: giveSkills(ports.skills, folder, "atlas"),
  });
  const child = await ports.spawnBoxed({
    kept,
    command,
    added: { ...ports.secretsOf(kept.job_id), ...added },
    output: null,
    log,
  });
  state.child = child;
  let gone = false;
  const exited = closed(child).then(() => {
    gone = true;
  });
  const server = new OpenCodeServer(port, password, repository);
  let settled: Exclude<News, "stepped" | null> | "gone" = "gone";
  let messages: Record<string, unknown>[] = [];
  state.ending = false;
  try {
    const deadline = Date.now() + READY_MS;
    while (!gone && state.halted === null && !(await server.answering())) {
      if (Date.now() > deadline) throw new OpenCodeDown("OpenCode didn't start answering.");
      await pause(AGAIN_MS);
    }
    if (gone || state.halted !== null) {
      throw new OpenCodeDown("OpenCode stopped before it answered.");
    }
    const session = kept.session ?? (await server.newSession(kept.job_id));
    kept.session = session;
    ports.keep(kept);
    await server.prompt(session, first.text, first.files);
    state.served = { server, session };
    for (const waited of state.pending.splice(0))
      await tell(ports, kept, state, waited, waited.mode);
    for (;;) {
      let news: News;
      try {
        news = await server.news(session, QUIET_MS);
      } catch (down) {
        if (gone) break;
        if (!(down instanceof OpenCodeDown)) throw down;
        await pause(AGAIN_MS);
        continue;
      }
      if (news === null || news === "stepped") continue;
      if (state.interrupting) {
        await pause(AGAIN_MS);
        continue;
      }
      settled = news;
      // From here a follow-up waits for the job's next turn; one told as the turn settled may
      // have started the next turn here, which is watched on.
      state.ending = true;
      await state.telling;
      if ((await server.settled(session).catch(() => news)) !== null) break;
      state.ending = false;
    }
    messages = await server.messages(session).catch(() => []);
  } catch (down) {
    if (!(down instanceof OpenCodeDown)) throw down;
    if (state.halted === null) return brokeDown(kept, down.message, log, logFrom);
  } finally {
    state.served = null;
    ports.keepMessages(kept.job_id, messages);
    if (!gone && child.pid !== undefined) await ports.stop(child.pid);
    await exited;
    state.child = null;
  }
  const summary = lastWords(messages);
  if (state.halted !== null || settled === "interrupted") {
    return settledAs("stopped", null, kept, summary);
  }
  if (settled === "succeeded") return settledAs("done", null, kept, summary);
  if (settled === "failed") return settledAs("failed", failure(messages), kept, summary);
  return brokeDown(kept, "OpenCode's server ended mid-turn.", log, logFrom);
}

/** A turn its server broke off: said to the user and the model in plain words, what OpenCode
 * said and wrote kept in the app's log. */
function brokeDown(kept: Kept, why: string, log: string, logFrom: number): Outcome {
  const wrote = readText(log).slice(logFrom).trim().slice(-LOG_TAIL);
  console.warn(`[coding-jobs] ${kept.job_id}: ${why}${wrote ? ` It wrote: ${wrote}` : ""}`);
  return settledAs("failed", STOPPED_WORKING, kept);
}

/** Tells Atlas's coding agent a follow-up as `mode` says, once its server answers: at its next
 * step, after its current reply, or after stopping its turn; else (its server not answering yet,
 * or its turn ending) keeps it for then, or for the job's next turn. */
export async function tell(
  ports: TurnPorts,
  kept: Kept,
  state: Live,
  ask: Ask,
  mode: MacReplyMode = "queue",
): Promise<void> {
  if (state.served === null || state.ending) {
    if (mode === "interrupt") state.pending.unshift(ask);
    else state.pending.push(ask);
    return;
  }
  const { server, session } = state.served;
  kept.turns += 1;
  const said = ports.take(kept, ask);
  const told = (async () => {
    if (mode !== "interrupt") return server.prompt(session, said.text, said.files, mode);
    state.interrupting = true;
    try {
      await server.interrupt(session);
      await server.prompt(session, said.text, said.files, "queue");
    } finally {
      state.interrupting = false;
    }
  })();
  state.telling = Promise.all([state.telling, told.catch(() => undefined)]).then(() => undefined);
  return told;
}

/** How a turn of Atlas's coding agent ended, in the shape every coding agent's turn ends in. */
function settledAs(
  state: Outcome["state"],
  error: string | null,
  kept: Kept,
  summary = "",
): Outcome {
  return { state, error, trouble: null, session: kept.session, summary };
}

/** A port free on loopback now, for a server of the job's own. */
function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.on("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      const port = typeof address === "object" && address ? address.port : 0;
      probe.close(() => resolve(port));
    });
  });
}
