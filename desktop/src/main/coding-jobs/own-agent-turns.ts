// The user's own coding agent (Claude Code or Codex) taking a coding job's turns on this Mac.
import { existsSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import type {
  CodingChangesOnTheMac,
  CodingMcpBridge,
  CodingPendingPermission,
  CodingRelay,
} from "../../contract/generated";
import { pendingPermissionOf } from "./acp-program";
import {
  jsonLines,
  type Line,
  type Outcome,
  type OwnAgent,
  PROGRAMS,
  type SessionSpec,
} from "./programs";
import { forwardMcp } from "./mcp-bridge";
import { forwardRelay } from "./relay";
import { giveSkills } from "./skills";
import { fromRepository, newest } from "./transcript";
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

const WATCH_MS = 350;
const CHANGES_THROTTLE_MS = 1_500;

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
    const again =
      ran.died && ran.told > 0 && ran.outcome.trouble === null && state.pending.length > 0;
    if (!again) return ran.outcome;
    kept.turns += 1;
  }
}

async function ownProcess(
  ports: TurnPorts,
  kept: Kept,
  agent: OwnAgent,
  state: Live,
  binary: string,
): Promise<{ outcome: Outcome; died: boolean; told: number }> {
  const forwarder =
    (agent === "pi" || agent === "acp") && ports.relayOf(kept) !== null
      ? await forwardRelay(() => ports.relayOf(kept))
      : null;
  const mcpForwarder =
    ports.mcpOf?.(kept) != null ? await forwardMcp(() => ports.mcpOf?.(kept) ?? null) : null;
  try {
    return await ownProcessWithBridges(
      ports,
      kept,
      agent,
      state,
      binary,
      forwarder?.relay ?? null,
      mcpForwarder?.mcp ?? null,
    );
  } finally {
    await mcpForwarder?.close();
    await forwarder?.close();
  }
}

async function ownProcessWithBridges(
  ports: TurnPorts,
  kept: Kept,
  agent: OwnAgent,
  state: Live,
  binary: string,
  relay: CodingRelay | null,
  mcp: CodingMcpBridge | null,
): Promise<{ outcome: Outcome; died: boolean; told: number }> {
  const folder = ports.folderOf(kept.job_id);
  const repository = ports.repositoryOf(kept);
  const program = PROGRAMS[agent];
  const output = join(folder, "events.jsonl");
  const log = join(folder, "agent.log");
  const from = existsSync(output) ? statSync(output).size : 0;
  const logFrom = existsSync(log) ? statSync(log).size : 0;
  const resume = kept.session !== null && kept.resumable;
  if (!resume) kept.session = program.newSession();
  ports.keep(kept);
  const spec: SessionSpec = {
    binary,
    repository,
    jobFolder: folder,
    output: "/dev/stdout",
    log: "/dev/stderr",
    session: kept.session,
    resume,
    brief: kept.brief,
    skills: giveSkills(ports.skills, folder, agent, { home: ports.home, repository }),
    model: kept.model,
    harness: kept.harness,
    relay,
    mcp,
    mode: kept.mode,
  };
  const { command, env: added } = program.process(spec);
  const jobSecrets = ports.secretsOf(kept.job_id);
  const acpRelayEnv = agent === "acp" && relay ? acpRelayEnvironment(relay, jobSecrets) : {};
  const merged =
    agent === "pi" || agent === "acp" ? { ...acpRelayEnv, ...jobSecrets, ...added } : added;
  const child = await ports.spawnBoxed({ kept, command, added: merged, told: true, output, log });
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
  let lastSaidCount = -1;
  let lastPermissionJson = "null";
  let lastChangesAt = 0;
  let cachedChanges: CodingChangesOnTheMac | null = null;
  try {
    for (;;) {
      const over = gone || state.halted !== null;
      const said = saidSince(ports, kept, from);
      if (over) {
        died = state.halted === null;
        went = program.outcome(said, state.halted !== null);
        break;
      }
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
      for (const [asked, line] of program.answers(said, session.answered, kept.mode)) {
        session.write([line]);
        session.answered.add(asked);
      }
      const pending: CodingPendingPermission | null =
        agent === "acp" && kept.mode === "build"
          ? pendingPermissionOf(said, session.answered)
          : null;
      state.pendingPermission = pending;
      const permissionJson = JSON.stringify(pending);
      if (
        ports.onProgress &&
        (said.length !== lastSaidCount || permissionJson !== lastPermissionJson)
      ) {
        lastSaidCount = said.length;
        lastPermissionJson = permissionJson;
        const now = Date.now();
        if (
          ports.changesOf &&
          (lastChangesAt === 0 || now - lastChangesAt >= CHANGES_THROTTLE_MS)
        ) {
          lastChangesAt = now;
          cachedChanges = await ports.changesOf(kept).catch(() => cachedChanges);
        }
        const { entries, cut } = newest(fromRepository(program.entries(said), repository));
        ports.onProgress({
          job_id: kept.job_id,
          entries,
          cut,
          changes: cachedChanges,
          pending_permission: pending,
        });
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
    state.pendingPermission = null;
    state.session = null;
    if (!gone && child.pid !== undefined) await ports.stop(child.pid);
    await exited;
    // What still reads the process's input (Codex's command line feeds it on) sees its end.
    child.stdin?.end();
    state.child = null;
  }
  const outcome = explained(went, log, logFrom);
  if (outcome.session) kept.session = outcome.session;
  kept.resumable = kept.resumable || (session.told > 0 && kept.session !== null);
  ports.keep(kept);
  return { outcome, died, told: session.told };
}

function acpRelayEnvironment(
  relay: CodingRelay,
  secrets: Record<string, string> | undefined,
): Record<string, string> {
  if (relay.wire === "messages") {
    if (secrets?.["ANTHROPIC_API_KEY"]) return {};
    return {
      ANTHROPIC_BASE_URL: relay.base_url.replace(/\/v1\/?$/, ""),
      ANTHROPIC_API_KEY: relay.token,
    };
  }
  if (secrets?.["OPENAI_API_KEY"]) return {};
  return {
    OPENAI_BASE_URL: relay.base_url,
    OPENAI_API_KEY: relay.token,
  };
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
  if (program.tell(said, session.told + 1, "", [], kept.model) === null) return false;
  if (session.told > 0) kept.turns += 1;
  const { text, shown } = ports.take(kept, ask);
  const promptText =
    kept.agent === "acp" && kept.turns === 1 && !kept.resumable && kept.brief
      ? `${kept.brief}\n\n${text}`
      : text;
  session.told += 1;
  session.write(program.tell(said, session.told, promptText, shown, kept.model) ?? []);
  return true;
}

function readBytes(path: string): Buffer {
  try {
    return readFileSync(path);
  } catch {
    return Buffer.alloc(0);
  }
}
