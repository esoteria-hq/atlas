// A decision whose acknowledgement was lost keeps its identity until the engine confirms it.
import type { ApprovalCard, ApprovalDecision } from "../../contract/generated";
import { type EngineClient, EngineError, NotSentError, reason } from "../api";
import { after, type Cancel } from "../lib/timers";
import { NOT_SENT } from "../../shared/reach";
import type { CardsShown } from "./chat-cards";

interface DecisionKey {
  cardId: string;
  decision: ApprovalDecision;
  revision: number;
}
interface Recovery {
  engine: EngineClient;
  shown: CardsShown;
  cardId: string;
  decisionId: string;
}

const PREFIX = "atlas.card-decision.";
const identities = new Map<string, string>();
const uncertain =
  "Waiting to confirm whether Atlas accepted this decision. Reconnecting will check it; this is not a confirmed failure.";

export function decisionIdentity({ cardId, decision, revision }: DecisionKey): string {
  const key = `${PREFIX}${cardId}.${decision}.${revision}`;
  const memory = identities.get(key);
  if (memory) return memory;
  try {
    const saved = localStorage.getItem(key);
    if (saved && /^[a-zA-Z0-9-]{1,128}$/.test(saved)) {
      identities.set(key, saved);
      return saved;
    }
  } catch {
    /* A blocked store still keeps this window's operation identity. */
  }
  const id = crypto.randomUUID();
  identities.set(key, id);
  try {
    localStorage.setItem(key, id);
  } catch {
    /* The engine also fences every card version. */
  }
  return id;
}

export function forgetDecision({ cardId, decision, revision }: DecisionKey): void {
  const key = `${PREFIX}${cardId}.${decision}.${revision}`;
  identities.delete(key);
  try {
    localStorage.removeItem(key);
  } catch {
    /* A stale stored identity is safe to query again. */
  }
}

/** The engine refused the decision, or it never left this window (no connection to send it on):
 * either way nothing was done, and nothing waits to confirm. */
export const definiteRefusal = (error: unknown): boolean =>
  error instanceof NotSentError || (error instanceof EngineError && error.code !== null);

/** What the engine says of a decision: done (as the card now stands), never received, or no
 * answer (the connection failed on the way). */
type DecisionStatus =
  { kind: "landed"; card: ApprovalCard } | { kind: "never" } | { kind: "unanswered" };

async function statusOf({ engine, shown, cardId, decisionId }: Recovery): Promise<DecisionStatus> {
  try {
    const { card, problem } = await engine.request("approval.decision_status", {
      decision_id: decisionId,
    });
    if (!card) return { kind: "never" };
    shown.updateCard(cardId, { card, deciding: false, problem: problem ?? null });
    return { kind: "landed", card };
  } catch {
    return { kind: "unanswered" };
  }
}

/** Checks a recorded decision without approving or retrying anything. */
export async function recoverDecision(recovery: Recovery): Promise<ApprovalCard | null> {
  const status = await statusOf(recovery);
  return status.kind === "landed" ? status.card : null;
}

/** How often, and how many times, a decision waiting to confirm is checked again while the
 * connection stays open: a request that gave up on an open connection may still land. */
const CHECK_AGAIN_MS = 5_000;
const CHECKS_WHILE_OPEN = 24;
/** Once connected again, how many checks in a row the engine must answer that it never got the
 * decision before the card says so: the second gives a decision still being done on the engine as
 * the connection dropped time to land. */
const NEVERS_AFTER_RECONNECT = 2;
const NEVER_REACHED = "That didn't reach Atlas, so nothing was done.";

/** Where confirming a decision stands: waiting for its next check (on a timer while connected,
 * at once on reconnecting), asking the engine, or settled once the engine said how it went. */
type Confirming =
  { kind: "waiting"; cancel: Cancel | null } | { kind: "asking" } | { kind: "settled" };

/** Shows the decision as waiting to confirm, then checks it with the engine until it answers:
 * every few seconds while connected, and again on each reconnect. Connected again, an engine that
 * still has no such decision after `NEVERS_AFTER_RECONNECT` checks never got it: the card says so
 * and waits as before, its keys back. */
export function unconfirmedDecision({
  engine,
  shown,
  cardId,
  decisionId,
  recovered,
}: Recovery & {
  recovered: (card: ApprovalCard) => void;
}): void {
  shown.updateCard(cardId, { deciding: false, problem: uncertain });
  let confirming: Confirming = { kind: "waiting", cancel: null };
  let checks = 0;
  // Checks since the last reconnect that answered the engine never got it; null before one.
  let nevers: number | null = null;
  const move = (next: Confirming) => {
    if (confirming.kind === "settled") return;
    if (confirming.kind === "waiting") confirming.cancel?.();
    confirming = next;
  };
  const wait = () => {
    const timed = engine.state === "open" && checks < CHECKS_WHILE_OPEN;
    move({ kind: "waiting", cancel: timed ? after(CHECK_AGAIN_MS, ask) : null });
  };
  const settle = () => {
    move({ kind: "settled" });
    stop();
  };
  const ask = () => {
    checks += 1;
    move({ kind: "asking" });
    void statusOf({ engine, shown, cardId, decisionId }).then((status) => {
      if (status.kind === "landed") {
        settle();
        recovered(status.card);
        return;
      }
      if (status.kind === "never" && nevers !== null) nevers += 1;
      if (nevers !== null && nevers >= NEVERS_AFTER_RECONNECT) {
        settle();
        shown.updateCard(cardId, { deciding: false, problem: NEVER_REACHED });
        return;
      }
      wait();
    });
  };
  const stop = engine.onState((state) => {
    if (state !== "open" || confirming.kind !== "waiting") return;
    checks = 0;
    nevers = 0;
    ask();
  });
  wait();
}

export const refusedDecision = (error: unknown): string =>
  // Past tense: the line stays true once Atlas is back.
  error instanceof NotSentError ? NOT_SENT : `Atlas couldn't do that. ${reason(error)}`;
