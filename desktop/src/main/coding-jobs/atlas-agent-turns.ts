// Atlas's coding agent taking a coding job's turns on this Mac: OpenCode served in the job's box
// through the model relay (`opencode.ts`), told the turn's prompt and each follow-up in the job's
// session, and watched through its event stream until its turn settles.
import { randomBytes } from "node:crypto";
import { existsSync, statSync } from "node:fs";
import { createServer } from "node:net";
import { join } from "node:path";
import type { CodingMcpBridge, CodingRelay, MacReplyMode } from "../../contract/generated";
import { failure, lastWords, type News, OpenCodeDown, OpenCodeServer, serve } from "./opencode";
import type { Outcome } from "./programs";
import { forwardMcp } from "./mcp-bridge";
import { forwardRelay } from "./relay";
import { STATE } from "./box";
import { giveSkills } from "./skills";
import { fromRepository, newest, openCodeEntries } from "./transcript";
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
import { COMPUTER } from "../computer-word";

const READY_MS = 60_000;
const QUIET_MS = 30_000;
const AGAIN_MS = 200;
const LOG_TAIL = 600;
const STOPPED_WORKING = `Atlas's coding agent stopped working on this ${COMPUTER} before it finished; what it did so far is in the job's folder.`;

/** Atlas's coding agent's work on the job: OpenCode served in the job's box, watched through its
 * event stream until its turn settles; its model calls go through a forwarder that adds the newest
 * relay token (`relay.ts`). */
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
  const mcpForwarder =
    ports.mcpOf?.(kept) != null ? await forwardMcp(() => ports.mcpOf?.(kept) ?? null) : null;
  try {
    return await servedThrough(
      ports,
      kept,
      state,
      binary,
      first,
      forwarder.relay,
      mcpForwarder?.mcp ?? null,
    );
  } finally {
    await mcpForwarder?.close();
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
  mcp: CodingMcpBridge | null,
): Promise<Outcome> {
  const folder = ports.folderOf(kept.job_id);
  const repository = ports.repositoryOf(kept);
  const log = join(folder, "agent.log");
  const logFrom = existsSync(log) ? statSync(log).size : 0;
  const port = await freePort();
  const password = randomBytes(24).toString("base64url");
  const { command, env: added } = serve({
    binary,
    repository,
    state: join(folder, STATE, "opencode"),
    log: "/dev/stderr",
    port,
    relay,
    password,
    brief: kept.brief,
    skills: giveSkills(ports.skills, folder, "atlas", { home: ports.home, repository }),
    mcp,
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
    let lastProgressDigest = "";
    const pushProgress = async () => {
      if (!ports.onProgress) return;
      const current = await server.messages(session).catch(() => null);
      if (!current) return;
      const { entries, cut } = newest(fromRepository(openCodeEntries(current), repository));
      const changes = (await ports.changesOf?.(kept).catch(() => null)) ?? null;
      const digest = JSON.stringify({ entries, cut, changes });
      if (digest === lastProgressDigest) return;
      lastProgressDigest = digest;
      ports.onProgress({
        job_id: kept.job_id,
        entries,
        cut,
        changes,
        pending_permission: null,
      });
    };
    await pushProgress();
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
      if (news === null || news === "stepped") {
        await pushProgress();
        continue;
      }
      if (state.interrupting) {
        await pause(AGAIN_MS);
        continue;
      }
      settled = news;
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

function settledAs(
  state: Outcome["state"],
  error: string | null,
  kept: Kept,
  summary = "",
): Outcome {
  return { state, error, trouble: null, session: kept.session, summary };
}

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
