// The engine as Compose reaches it from main: its own connection to /ws, beside the main window's.
import { spokenDecideFields } from "../../shared/spoken-rule";
import { randomUUID } from "node:crypto";
import { WAIT_MEANINGS } from "../../contract/generated";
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

export function composeEngine(client: EngineClient): ComposeEngine {
  const decisions = new Map<string, string>();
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
    submit: async (instruction, screen) =>
      (await client.once("compose.submit", { instruction, screen }).then(answerOf)).session_id,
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
    interrupt: (sessionId) => {
      client.once("session.interrupt", { session_id: sessionId }).catch(() => undefined);
    },
    modelKey: () => client.request("model_key.get", {}),
    onEvent: (listener) => {
      let active = true;
      const timers = new Map<string, ReturnType<typeof setTimeout>>();
      const restoring = new Set<string>();
      const heard: typeof listener = (event) => {
        if (active) listener(event);
      };
      const recover = async (sessionId: string): Promise<void> => {
        if (!active || restoring.has(sessionId)) return;
        restoring.add(sessionId);
        clearTimeout(timers.get(sessionId));
        try {
          await restore(client, sessionId, heard);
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
    onCardChange: (listener) =>
      client.on("approval.update", (event) => listener(event.payload.card)),
    onReach: (listener) => client.onState((state) => listener(state === "open")),
    onLost: (listener) =>
      client.onState((state) => {
        if (state !== "open") listener();
      }),
  };
}

async function restore(
  client: EngineClient,
  sessionId: string,
  listener: Parameters<ComposeEngine["onEvent"]>[0],
): Promise<void> {
  const resumed = await client.request("session.resume", { session_id: sessionId });
  const { tasks } = await client.request("task.list", { session_id: sessionId });
  const task = tasks
    .filter((task) => task.parent_id === null && !task.superseded)
    .sort((left, right) => right.created_at - left.created_at)
    .at(0);
  if (!task) return;
  const blocked = task.status === "waiting" && WAIT_MEANINGS[task.wait_reason ?? ""] !== "working";
  if (!["completed", "failed", "stopped"].includes(task.status) && !blocked) return;
  const waitingOnApproval =
    task.status === "waiting" && WAIT_MEANINGS[task.wait_reason ?? ""] === "approval";
  const asks =
    task.wait_reason === "answer" || task.wait_reason === "check-in" || waitingOnApproval;
  if (task.wait_reason === "answer") {
    const { questions } = await client.request("task.questions", { task_id: task.id });
    listener({
      type: "questions.asked",
      session_id: sessionId,
      seq: resumed.latest_seq,
      payload: {
        questions,
        tool_call_id: task.steps?.filter((step) => ASKS.has(step.name)).at(-1)?.call_id ?? task.id,
      },
    });
  }
  if (waitingOnApproval) {
    const { cards } = await client.request("approval.list", {});
    for (const card of cards) {
      if (card.session_id === sessionId && card.status === "pending")
        listener({
          type: "approval.request",
          session_id: sessionId,
          seq: resumed.latest_seq,
          payload: { card },
        });
    }
  }
  listener({
    type: "message.complete",
    session_id: sessionId,
    seq: resumed.latest_seq,
    payload: {
      status:
        task.status === "completed" || asks
          ? "complete"
          : task.status === "stopped"
            ? "interrupted"
            : "error",
      text: task.result,
      error:
        task.status === "failed" || (blocked && !asks)
          ? task.result || "Atlas needs your help to continue."
          : null,
      acted: false,
      to_type: false,
      checked_in: task.wait_reason === "check-in",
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
}
