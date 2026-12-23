// The chat store's open session: following its events, opening a stored one, starting a fresh one.
import {
  type AttachedCard,
  type ChatMode,
  type Effort,
  RPC_ERROR_CODES,
  type SessionEvent,
  type SessionHistoryResult,
} from "../../contract/generated";
import { type EngineClient, EngineError, reason } from "../api";
import { type ChatCopies, NEWEST_TURNS, OLDER_TURNS } from "../api/chat-pages";
import { fromHistory, withHistory, withInflight, withNextLooks } from "./chat-history";
import type { SessionList } from "./sessions";
import {
  aReplyStreams,
  type ChatState,
  ERRORS,
  isStreaming,
  type StartedFrom,
  type Transcript,
  type TranscriptMessage,
} from "./chat-transcript";

/** The engine no longer has the session: it restarted, or the session was deleted. */
export const isGone = (error: unknown) =>
  error instanceof EngineError && error.code === RPC_ERROR_CODES.SESSION_NOT_FOUND;

export type OpenSession = ReturnType<typeof createOpenSession>;

const KEPT_CHATS = 20;

/**
 * Which session the transcript shows, its events going to `onEvent`. A dropped connection leaves
 * a reply going (the engine client replays what it missed); the session reloads only when it goes
 * stale, when a load failed for want of a connection, or when a run this window isn't showing
 * starts.
 */
export interface NewChatOptions {
  chatMode?: ChatMode;
  modelOverride?: string | null;
  effortOverride?: Effort | null;
}

export type SessionListRef = Pick<SessionList, "$sessions" | "refresh">;

export function createOpenSession(
  engine: EngineClient,
  transcript: Transcript,
  onEvent: (event: SessionEvent) => void,
  copies: ChatCopies | null = null,
  sessions: SessionListRef | null = null,
) {
  const { $chat, update } = transcript;
  let generation = 0;
  let stopSessionEvents: (() => void) | undefined;
  const kept = new Map<string, KeptChat>();
  const keep = () => keepChat(kept, $chat.get());
  let olderComing: number | null = null;
  let readThisVisit = false;
  let soughtThisVisit = new Map<string, number>();
  const missedCards = new Map<string, Set<string>>();
  let modelMutationId = 0;
  let pendingModelSession: string | null = null;

  const watch = () => {
    const mine = generation;
    return () => mine === generation;
  };

  const showOlderOnce = async (): Promise<void> => {
    const { older } = $chat.get();
    if (older === null || older === olderComing) return;
    olderComing = older;
    await showOlder(engine, transcript, watch);
    olderComing = null;
  };

  const switchTo = (sessionId: string | null, state: Partial<ChatState> = {}) => {
    generation += 1;
    readThisVisit = false;
    soughtThisVisit = new Map();
    stopSessionEvents?.();
    stopSessionEvents = sessionId ? engine.onSession(sessionId, onEvent) : undefined;
    update(() => ({
      sessionId,
      refreshWhenBack: false,
      startedFrom: null,
      attachedCard: null,
      statusLine: null,
      onCloudComputer: false,
      lastInputTokens: null,
      ...state,
    }));
  };

  const load = async (sessionId: string) => {
    generation += 1;
    const current = watch();
    update(() => ({ opening: true, refreshWhenBack: false }));
    try {
      const keepShown = readThisVisit;
      if (await showStored(engine, transcript, sessionId, current, { copies, keepShown }))
        readThisVisit = true;
    } catch (error) {
      if (!current()) return;
      if (error instanceof EngineError && error.code === null) {
        update(() => ({ opening: false, refreshWhenBack: true }));
        return;
      }
      update(() => ({ opening: false }));
      if (isGone(error)) {
        kept.delete(sessionId);
        copies?.drop(sessionId);
        switchTo(null);
      }
      transcript.sayFailed(isGone(error) ? ERRORS.gone : ERRORS.notOpened(reason(error)));
    }
  };

  return {
    switchTo,
    watch,
    /** The reply this event belongs to is on screen. If not, another computer started the run:
     * reload the session to show its message and the reply so far. */
    showsRun(): boolean {
      const { messages, opening, sessionId } = $chat.get();
      if (aReplyStreams(messages)) return true;
      if (!opening && sessionId) void load(sessionId);
      return false;
    },
    /** Atlas said something by itself: read the open session again to show it, unless a reply
     * is streaming in it, whose own events are on screen. */
    readAgain(): void {
      const { messages, opening, sessionId } = $chat.get();
      if (!aReplyStreams(messages) && !opening && sessionId) void load(sessionId);
    },
    reload(sessionId: string) {
      if (sessionId === $chat.get().sessionId) void load(sessionId);
    },
    open(sessionId: string) {
      if (sessionId === $chat.get().sessionId) {
        if (engine.state !== "open") update(() => ({ refreshWhenBack: true }));
        return;
      }
      keep();
      const keptEntry = kept.get(sessionId);
      const meta =
        sessionMetaOf(sessions, sessionId) ??
        (keptEntry
          ? {
              chatMode: keptEntry.chatMode,
              modelOverride: keptEntry.modelOverride,
              effortOverride: keptEntry.effortOverride,
            }
          : { chatMode: "teammate" as ChatMode, modelOverride: null, effortOverride: null });
      switchTo(sessionId, { ...(keptEntry ?? keptPage(copies?.read(sessionId))), ...meta });
      void load(sessionId);
    },
    showOlder: showOlderOnce,
    /** The open chat's waiting cards (by key) not in what it shows: read its next earlier page
     * for them, each up to `CARD_PAGES` pages per visit; one still not found by then, or with the
     * whole chat read, is a miss this window remembers for the chat and never looks for again. */
    async readEarlierFor(cards: readonly string[]): Promise<void> {
      const { sessionId, older } = $chat.get();
      if (!sessionId || (older !== null && older === olderComing)) return;
      const missed = missedCards.get(sessionId) ?? new Set<string>();
      missedCards.set(sessionId, missed);
      const looking = cards.filter((card) => !missed.has(card));
      for (const card of looking)
        if (older === null || (soughtThisVisit.get(card) ?? 0) >= CARD_PAGES) missed.add(card);
      const seeking = looking.filter((card) => !missed.has(card));
      if (!seeking.length) return;
      for (const card of seeking) soughtThisVisit.set(card, (soughtThisVisit.get(card) ?? 0) + 1);
      await showOlderOnce();
    },
    startNew(
      from: StartedFrom | null = null,
      card: AttachedCard | null = null,
      options: NewChatOptions = {},
    ) {
      keep();
      pendingModelSession = null;
      switchTo(null, {
        messages: [],
        opening: false,
        older: null,
        startedFrom: from,
        attachedCard: card,
        chatMode: options.chatMode ?? "direct",
        modelOverride: options.modelOverride ?? null,
        effortOverride: options.effortOverride ?? null,
      });
    },
    async setModel(modelOverride: string | null, effortOverride: Effort | null): Promise<boolean> {
      const nextModel = modelOverride?.trim() || null;
      const sessionId = $chat.get().sessionId;
      update(() => ({ modelOverride: nextModel, effortOverride }));
      if (!sessionId) return true;
      const myMutation = ++modelMutationId;
      pendingModelSession = sessionId;
      try {
        const saved = await engine.once(
          "session.set_model",
          {
            session_id: sessionId,
            model_override: nextModel,
            effort_override: effortOverride,
          },
          { fresh: true },
        );
        if (myMutation === modelMutationId) {
          pendingModelSession = null;
          if ($chat.get().sessionId === sessionId) {
            update(() => ({
              modelOverride: saved.model_override,
              effortOverride: saved.effort_override,
            }));
          }
        }
        sessions?.refresh();
        return true;
      } catch {
        if (myMutation === modelMutationId) pendingModelSession = null;
        return false;
      }
    },
    isModelPending(): boolean {
      const { sessionId } = $chat.get();
      return sessionId !== null && pendingModelSession === sessionId;
    },
    detachCard() {
      update(() => ({ attachedCard: null }));
    },
    /** Follow the engine while the store is observed; returns the way to stop. */
    listen(): () => void {
      update(() => ({ connection: engine.state }));
      const sessionId = $chat.get().sessionId;
      if (sessionId) stopSessionEvents = engine.onSession(sessionId, onEvent);
      const stopState = engine.onState((connection) => {
        update(() => ({ connection }));
        const { sessionId, refreshWhenBack } = $chat.get();
        if (connection === "open" && refreshWhenBack && sessionId) void load(sessionId);
      });
      const stopStale = engine.onStale((stale) => {
        if (stale === $chat.get().sessionId) void load(stale);
      });
      const stopSessions =
        sessions?.$sessions.listen(() => {
          const current = $chat.get();
          if (!current.sessionId || pendingModelSession === current.sessionId) return;
          const meta = sessionMetaOf(sessions, current.sessionId);
          if (!meta) return;
          if (
            meta.chatMode !== current.chatMode ||
            meta.modelOverride !== current.modelOverride ||
            meta.effortOverride !== current.effortOverride
          ) {
            update(() => meta);
          }
        }) ?? (() => undefined);
      return () => {
        stopState();
        stopStale();
        stopSessions();
        stopSessionEvents?.();
      };
    },
  };
}

type KeptChat = Pick<
  ChatState,
  "messages" | "older" | "chatMode" | "modelOverride" | "effortOverride"
>;

type SessionMeta = Pick<ChatState, "chatMode" | "modelOverride" | "effortOverride">;

function sessionMetaOf(sessions: SessionListRef | null, sessionId: string): SessionMeta | null {
  if (!sessions) return null;
  const state = sessions.$sessions.get();
  const entry = state.sessions.find((item) => item.id === sessionId);
  if (entry) {
    return {
      chatMode: entry.chat_mode ?? "teammate",
      modelOverride: entry.model_override ?? null,
      effortOverride: entry.effort_override ?? null,
    };
  }
  const hit = state.found?.find((item) => item.id === sessionId);
  if (hit) {
    return {
      chatMode: hit.chat_mode ?? "teammate",
      modelOverride: null,
      effortOverride: null,
    };
  }
  return null;
}

const keptPage = (
  page: SessionHistoryResult | undefined,
): Pick<ChatState, "messages" | "older"> => ({
  messages: page?.messages.map(fromHistory) ?? [],
  older: page?.older ?? null,
});

function keepChat(kept: Map<string, KeptChat>, chat: ChatState) {
  const { sessionId, opening, messages, older, chatMode, modelOverride, effortOverride } = chat;
  if (!sessionId || opening) return;
  kept.delete(sessionId);
  kept.set(sessionId, { messages, older, chatMode, modelOverride, effortOverride });
  const oldest = kept.keys().next();
  if (kept.size > KEPT_CHATS && !oldest.done) kept.delete(oldest.value);
}

async function showStored(
  engine: EngineClient,
  transcript: Transcript,
  sessionId: string,
  current: () => boolean,
  { copies, keepShown }: { copies: ChatCopies | null; keepShown: boolean },
): Promise<boolean> {
  const resumed = await engine.request("session.resume", { session_id: sessionId });
  if (!current()) return false;
  transcript.update(({ messages }) => ({
    messages: withInflight(messages, resumed.inflight, transcript.newReply),
    statusLine: resumed.status_line ?? resumed.inflight?.status_line ?? null,
    onCloudComputer: Boolean(resumed.on_cloud_computer || resumed.inflight?.on_cloud_computer),
  }));
  const history = await pageOf(engine, sessionId, null);
  copies?.write(sessionId, history);
  if (!current()) return false;
  transcript.update(({ messages, older }) => {
    const earlier = keepShown ? shownBefore(messages, history) : [];
    return {
      opening: false,
      older: earlier.length ? older : (history.older ?? null),
      messages: withNextLooks(
        [...earlier, ...withHistory(messages, history.messages)],
        history.next_looks,
      ),
    };
  });
  return true;
}

function shownBefore(messages: TranscriptMessage[], page: SessionHistoryResult) {
  const first = page.messages[0];
  if (!first) return [];
  const end = messages.findIndex((message) => {
    if (isStreaming(message)) return true;
    const stored = storedIdOf(message);
    return message.role === "rep"
      ? stored === null || stored >= first.id
      : (stored ?? 0) >= first.id;
  });
  return end === -1 ? messages : messages.slice(0, end);
}

const storedIdOf = (message: TranscriptMessage): number | null =>
  message.role === "rep"
    ? message.messageId
    : message.id.startsWith("s")
      ? Number(message.id.slice(1))
      : null;

const CARD_PAGES = 1;

const pageOf = (engine: EngineClient, sessionId: string, before: number | null) =>
  engine.request("session.history", {
    session_id: sessionId,
    turns: before === null ? NEWEST_TURNS : OLDER_TURNS,
    before,
  });

async function showOlder(engine: EngineClient, transcript: Transcript, watch: () => () => boolean) {
  const { sessionId, older } = transcript.$chat.get();
  if (!sessionId || older === null) return;
  const current = watch();
  try {
    const page = await pageOf(engine, sessionId, older);
    if (!current()) return;
    transcript.update(({ messages }) => ({
      older: page.older ?? null,
      messages: [...page.messages.map(fromHistory), ...messages],
    }));
  } catch (error) {
    if (current()) transcript.sayFailed(ERRORS.notOpened(reason(error)));
  }
}
