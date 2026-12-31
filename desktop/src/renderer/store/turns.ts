// Each chat's turn state: the one place the composer, Stop, the Status line and replies read
// whether Atlas is at work.
import { atom } from "nanostores";
import type { Turn, TurnStatePayload } from "../../contract/generated";
import { keyedTimers } from "../lib/timers";

type Asked = "send" | "stop" | null;

export interface ChatTurn {
  /** As the engine last said it; null for a chat it never told of. */
  said: Turn | null;
  asked: Asked;
}

/** No turn going, and none ended that this window knows of. */
export const IDLE: Turn = { state: "idle", ended: null };
const WORKING: Turn = { state: "working" };
const STOPPING: Turn = { state: "stopping" };
const HELD: Turn = { state: "held" };
const WAITING_ON_CHECK: Turn = { state: "waiting", on: "check" };

const FRESH_MS = 90_000;
/** How long an answer is taken to have set Atlas going in a chat with no turn told yet. */
const UNTOLD_MS = 20_000;

/** Atlas is at work on the turn (the moving orb, the Status line, a reply's keys held back). */
export const atWork = (turn: Turn): boolean =>
  turn.state === "working" || turn.state === "stopping";

/** The composer's Stop key for a turn: a Stop to press while Atlas is at work, while something
 * holds the turn back or while it waits on the user's word on whether an action went (Stop never
 * answers that), "stopping" once pressed, else none. */
export function stopKey(turn: Turn): "stop" | "stopping" | null {
  switch (turn.state) {
    case "working":
    case "held":
      return "stop";
    case "stopping":
      return "stopping";
    case "waiting":
      return turn.on === "check" ? "stop" : null;
    case "idle":
      return null;
    default: {
      const _exhaustive: never = turn;
      return _exhaustive;
    }
  }
}

/** The chat's turn now: as the engine said it (else `fallback`), with this window's ask over it. */
export function turnOf(chat: ChatTurn | undefined, fallback: Turn): Turn {
  const said = chat?.said ?? fallback;
  switch (chat?.asked ?? null) {
    case "stop":
      return stopKey(said) === "stop" ? STOPPING : said;
    case "send":
      return said.state === "stopping" ? said : WORKING;
    case null:
      return said;
  }
}

/** What the job's reads say of a chat the engine never told a turn state of. */
export function fallbackTurn({
  streaming,
  job,
}: {
  streaming: boolean;
  job: { working: boolean; held: string | null; canStop: boolean };
}): Turn {
  if (streaming || job.working) return WORKING;
  if (job.held) return HELD;
  if (job.canStop) return WAITING_ON_CHECK;
  return IDLE;
}

export type Turns = ReturnType<typeof createTurns>;

/** Hears each turn state the engine sends (`turn.state`) until the call it returns. */
export type HearTurns = (listener: (state: TurnStatePayload) => void) => () => void;

/** Every chat's turn as the engine says it, heard while `listen` runs. */
export function createTurns(hear: HearTurns) {
  const $turns = atom<ReadonlyMap<string, ChatTurn>>(new Map());
  const stale = keyedTimers<string>();
  const freshFor = new Map<string, number>();
  const turn = (sessionId: string): ChatTurn =>
    $turns.get().get(sessionId) ?? { said: null, asked: null };
  const set = (sessionId: string, chat: ChatTurn) => {
    const next = new Map($turns.get());
    next.set(sessionId, chat);
    $turns.set(next);
  };
  const keepFresh = (sessionId: string, ms: number) =>
    stale.start(sessionId, ms, () => {
      const { said } = turn(sessionId);
      set(sessionId, { said: said && atWork(said) ? IDLE : said, asked: null });
    });

  const heard = ({ session_id, turn: said, fresh_for }: TurnStatePayload) => {
    const ms = fresh_for * 1000;
    freshFor.set(session_id, ms);
    set(session_id, { said, asked: null });
    if (atWork(said)) keepFresh(session_id, ms);
    else stale.cancel(session_id);
  };

  return {
    $turns,
    /** Hear the engine's turn states; returns the way to stop. */
    listen(): () => void {
      const stop = hear(heard);
      return () => {
        stop();
        stale.cancelAll();
      };
    },
    /** The user sent a message in the chat: at work until the engine says, where it says turns.
     * Returns the way back for a message the engine refused or never had, which started nothing:
     * the turn goes back to what the engine last said. */
    sent(sessionId: string): () => void {
      const { said } = turn(sessionId);
      set(sessionId, { said, asked: said ? "send" : null });
      if (said) keepFresh(sessionId, freshFor.get(sessionId) ?? FRESH_MS);
      return () => {
        const now = turn(sessionId);
        if (now.asked !== "send") return;
        set(sessionId, { ...now, asked: null });
        if (!now.said || !atWork(now.said)) stale.cancel(sessionId);
      };
    },
    /** The user's answer to what Atlas waited on is on its way: at work until the engine says, in a
     * chat it has told no turn of too, which only a while can end. Returns the way back for an
     * answer that wasn't taken. */
    goesOn(sessionId: string): () => void {
      const { said } = turn(sessionId);
      set(sessionId, { said, asked: "send" });
      keepFresh(sessionId, said ? (freshFor.get(sessionId) ?? FRESH_MS) : UNTOLD_MS);
      return () => {
        const now = turn(sessionId);
        if (now.asked === "send") set(sessionId, { ...now, asked: null });
      };
    },
    /** The user pressed Stop: stopping until the engine says. Returns the way back for a Stop that
     * didn't get through, which leaves the turn as it stands. */
    stopAsked(sessionId: string): () => void {
      const before = turn(sessionId).asked;
      set(sessionId, { ...turn(sessionId), asked: "stop" });
      return () => {
        const now = turn(sessionId);
        if (now.asked === "stop") set(sessionId, { ...now, asked: before });
      };
    },
  };
}
