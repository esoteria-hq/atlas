// The engine as Compose reaches it from main: its own connection to /ws, beside the main window's.
import { spokenDecideFields } from "../../shared/spoken-rule";
import { randomUUID } from "node:crypto";
import { type ApprovalCard, type TaskView, WAIT_MEANINGS } from "../../contract/generated";
import { timeOptionsOf } from "../../shared/time-options";
import { stillWaiting } from "./drafted-card";
import { answerOf, EngineClient, EngineError, NotSentError } from "../../shared/engine-client";
import { type Connection, socketUrl } from "../connection";
import { openDeflatedSocket } from "../ws-socket";
import type { ComposeEngine } from "./controller";

/** Compose's question tool, by its name now or, in a task stored before the rename, its old one. */
const ASKS = new Set(["AskUserQuestion", "ask_user"]);

/** A connection kept up from now on, dialling the server client.json names at each connect. */
export function composeConnection(connection: () => Connection | null): EngineClient {
  const client = new EngineClient({
    address: async () => {
      const server = connection();
      return server ? { url: socketUrl(server, "/ws"), token: server.token } : null;
    },
    openSocket: openDeflatedSocket,
  });
  client.start();
  return client;
}

/** Each lock, sleep or sign-out goes under a key of its own: under one kept from a lost answer, a
 * later one would hear that answer and withdraw nothing. */
export function letGo(client: EngineClient): void {
  client.once("compose.release", {}, { fresh: true }).catch(() => undefined);
}

export function composeEngine(client: EngineClient, deviceId?: () => string | null): ComposeEngine {
  const decisions = new Map<string, string>();
  let zone: string | null = null;
  /** Times are drawn on the user's own clock, which may not be this computer's. */
  const readZone = () =>
    client.request("rep.get", {}).then(
      (user) => {
        zone = user.timezone?.name ?? null;
      },
      () => undefined,
    );
  const decide: ComposeEngine["decide"] = async (
    card,
    decision,
    by,
    expectedRevision = 1,
    spoken,
  ) => {
    const key = `${card}.${decision}.${expectedRevision}.${spoken?.confirmId ?? ""}`;
    const identity = decisions.get(key) ?? randomUUID();
    decisions.set(key, identity);
    try {
      const result = await client.request("approval.decide", {
        approval_id: card,
        decision,
        by,
        expected_revision: expectedRevision,
        decision_id: identity,
        ...spokenDecideFields(spoken),
      });
      decisions.delete(key);
      return result.card;
    } catch (error) {
      if (error instanceof NotSentError || (error instanceof EngineError && error.code !== null)) {
        decisions.delete(key);
        throw error;
      }
      const result = await client
        .request("approval.decision_status", { decision_id: identity })
        .catch(() => null);
      if (result?.problem) throw new Error(result.problem, { cause: error });
      if (result?.card) {
        decisions.delete(key);
        return result.card;
      }
      throw new Error(
        "Couldn't confirm whether Atlas accepted this decision. Check its card in Atlas before trying again.",
        { cause: error },
      );
    }
  };
  return {
    submit: async (instruction, screen, atPress, frontWindow) => {
      const device =
        atPress && screen.app?.trim() && screen.image && !screen.unseen ? deviceId?.() : null;
      const params = {
        instruction,
        screen,
        ...(device && { device_id: device }),
        ...(device && frontWindow && { front_window: frontWindow }),
      };
      return client.once("compose.submit", params).then(answerOf);
    },
    appAct: (words, yesWord) =>
      client.request("compose.app_act", { words, ...(yesWord ? { yes_word: yesWord } : {}) }),
    decide,
    revise: async (card, words, expectedRevision = 1) =>
      (
        await client
          .once("approval.revise", {
            approval_id: card,
            words,
            expected_revision: expectedRevision,
          })
          .then(answerOf)
      ).card,
    value: async (card, figure) =>
      (await client.once("approval.value", { approval_id: card, ...figure }).then(answerOf)).card,
    card: async (id) =>
      (await client.request("approval.list", {})).cards.find(
        (card) => card.id === id && card.status === "pending",
      ) ?? null,
    interrupt: (sessionId, messageId) => {
      if (messageId !== undefined) {
        stopGrant(client, sessionId, messageId).catch(() => undefined);
        return;
      }
      client.once("session.interrupt", { session_id: sessionId }).catch(() => undefined);
    },
    modelKey: () => client.request("model_key.get", {}),
    zone: () => zone,
    onEvent: (listener, stale) => {
      let active = true;
      const timers = new Map<string, ReturnType<typeof setTimeout>>();
      const restoring = new Set<string>();
      const heard: typeof listener = (event) => {
        if (!active) return;
        if (event.type === "questions.asked" && event.payload.questions.some(timeOptionsOf))
          void readZone();
        listener(event);
      };
      const recover = async (sessionId: string): Promise<void> => {
        if (!active || restoring.has(sessionId)) return;
        const messageId = stale?.(sessionId);
        if (stale && messageId === undefined) return;
        restoring.add(sessionId);
        clearTimeout(timers.get(sessionId));
        try {
          await restore(client, sessionId, messageId, heard);
          timers.delete(sessionId);
        } catch {
          if (active)
            timers.set(
              sessionId,
              setTimeout(() => void recover(sessionId), 5_000),
            );
        } finally {
          restoring.delete(sessionId);
        }
      };
      const stopEvents = client.onEvent(heard);
      const stopStale = client.onStale((sessionId) => {
        void recover(sessionId);
      });
      return () => {
        active = false;
        stopEvents();
        stopStale();
        for (const timer of timers.values()) clearTimeout(timer);
      };
    },
    onCardChange: (listener, shown, unverified) => {
      let version = 0;
      const updates = client.on("approval.update", ({ payload: { card } }) => {
        if (shown && sameCard(shown, card)) version++;
        listener(card);
      });
      if (!shown || !unverified || !computerGrant(shown)) return updates;
      const gaps = client.onStale((sessionId) => {
        if (sessionId !== shown.session_id) return;
        const snapshot = ++version;
        void recoverGrant(client, shown)
          .catch(() => null)
          .then((card) => {
            if (snapshot !== version) return;
            if (card) listener(card);
            else unverified();
          });
      });
      return () => {
        version++;
        gaps();
        updates();
      };
    },
    onReach: (listener) => client.onState((state) => listener(state === "open")),
    onLost: (listener) =>
      client.onState((state) => {
        if (state !== "open") listener();
      }),
  };
}

const sameCard = (a: ApprovalCard, b: ApprovalCard) =>
  a.id === b.id && a.kind === b.kind && a.session_id === b.session_id;

function computerGrant(card: ApprovalCard): boolean {
  return (
    card.kind === "mac_app.use" ||
    card.kind === "screen_control.lease" ||
    (card.kind === "auto_review.action" &&
      card.body.kind === card.kind &&
      card.body.resumes_voice_click === true)
  );
}

/** A sent grant may have already completed its continuation. Never restart it from a receipt. */
async function recoverGrant(
  client: EngineClient,
  shown: ApprovalCard,
): Promise<ApprovalCard | null> {
  const { cards } = await client.request("approval.list", { include_recent: true });
  const matches = cards.filter((card) => sameCard(shown, card));
  const card = matches[0];
  if (matches.length !== 1 || !card || !computerGrant(card) || card.status === "sent") return null;
  if (card.status !== "pending") return card;
  const task = await latestRoot(client, card.session_id);
  return task?.status === "waiting" &&
    task.wait_reason === "approval" &&
    !task.stop_requested &&
    task.pending_approval_ids?.includes(card.id) &&
    !card.review_problem &&
    stillWaiting(card)
    ? card
    : null;
}

/** The session is reused. Its newest root is authoritative only for the turn it names. */
async function latestRoot(client: EngineClient, sessionId: string): Promise<TaskView | undefined> {
  const { tasks } = await client.request("task.list", { session_id: sessionId, latest: true });
  const roots = tasks.filter(
    (task) => task.session_id === sessionId && task.parent_id === null && !task.superseded,
  );
  return roots.length === 1 ? roots[0] : undefined;
}

async function stopGrant(
  client: EngineClient,
  sessionId: string,
  messageId: number,
): Promise<void> {
  const task = await latestRoot(client, sessionId);
  if (!task || task.stop_requested || task.compose_message_id !== messageId) return;
  await client.once("task.stop", { task_id: task.id });
}

async function restore(
  client: EngineClient,
  sessionId: string,
  messageId: number | undefined,
  listener: Parameters<ComposeEngine["onEvent"]>[0],
): Promise<void> {
  const resumed = await client.request("session.resume", { session_id: sessionId });
  const task = await latestRoot(client, sessionId);
  const cursor = { session_id: sessionId, seq: resumed.latest_seq };
  const finish = (
    status: "complete" | "interrupted" | "error",
    text: string,
    error: string | null = null,
    checkedIn = false,
  ) =>
    listener({
      type: "message.complete",
      ...cursor,
      payload: {
        status,
        text,
        error,
        checked_in: checkedIn,
        acted: false,
        to_type: false,
        usage: {
          input_tokens: 0,
          cached_tokens: 0,
          cache_write_tokens: 0,
          output_tokens: 0,
          reasoning_tokens: 0,
          cost_usd: 0,
        },
      },
    });
  const unverified = () =>
    finish("error", "", "I couldn't verify this request. Check it in Atlas.");
  if (!task || (task.compose_message_id != null && task.compose_message_id !== messageId))
    return unverified();
  if (task.status === "stopped") return finish("interrupted", task.result);
  if (task.stop_requested) return unverified();
  if (task.status === "completed") return finish("complete", task.result);
  const wait = WAIT_MEANINGS[task.wait_reason ?? ""];
  if (task.status !== "failed" && (task.status !== "waiting" || wait === "working")) return;
  if (task.status === "waiting" && task.wait_reason === "reconciliation") {
    if (
      task.steps?.some((step) => step.name === "ClickInComputerApp" && step.status === "uncertain")
    )
      return finish(
        "error",
        "",
        "The click may have gone through. Check the app before trying again.",
      );
    return unverified();
  }
  if (task.status === "waiting" && wait === "approval") {
    const ids = task.pending_approval_ids;
    if (
      messageId === undefined ||
      task.compose_message_id !== messageId ||
      !ids?.length ||
      new Set(ids).size !== ids.length
    )
      return unverified();
    const { cards } = await client.request("approval.list", {});
    const pending = cards.filter(
      (card) => card.session_id === sessionId && ids.includes(card.id) && stillWaiting(card),
    );
    if (
      pending.length !== ids.length ||
      new Set(pending.map((card) => card.id)).size !== ids.length
    )
      return unverified();
    for (const card of pending)
      listener({ type: "approval.request", ...cursor, payload: { card } });
    return finish("complete", task.result);
  }
  if (task.status === "waiting" && task.wait_reason === "answer") {
    const { questions } = await client.request("task.questions", { task_id: task.id });
    listener({
      type: "questions.asked",
      ...cursor,
      payload: {
        questions,
        tool_call_id: task.steps?.filter((step) => ASKS.has(step.name)).at(-1)?.call_id ?? task.id,
      },
    });
    return finish("complete", task.result);
  }
  if (task.status === "waiting" && task.wait_reason === "check-in")
    return finish("complete", task.result, null, true);
  finish("error", task.result, task.result || "Atlas needs your help to continue.");
}
