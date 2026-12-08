// The chat store's open session: following its events, opening a stored one, starting a fresh one.
import {
  RPC_ERROR_CODES,
  type SessionEvent,
  type SessionHistoryResult,
  type TurnStatePayload,
} from "../../contract/generated";
import { type EngineClient, EngineError, reason } from "../api";
import { type ChatCopies, NEWEST_TURNS, OLDER_TURNS } from "../api/chat-pages";
import { fromHistory, withHistory, withInflight, withNextLooks } from "./chat-history";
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

type ReplyEnding = Extract<SessionEvent, { type: "message.complete" }>;
type ModelHold = {
  replyId: string;
  askId: string;
  messageId: number | null;
  taskId: string | null;
};

const KEPT_CHATS = 20;

function withoutModelHold(messages: TranscriptMessage[], replyId: string): TranscriptMessage[] {
  return messages.flatMap((reply): TranscriptMessage[] => {
    if (reply.role !== "atlas" || reply.id !== replyId) return [reply];
    return reply.parts.length || reply.callIds.length
      ? [{ ...reply, status: "cleared-model-hold", error: null }]
      : [];
  });
}

function heldOnModel(ending: ReplyEnding | undefined): boolean {
  return (
    ending?.payload.status === "error" &&
    ending.payload.held === true &&
    ending.payload.reason === "model_off"
  );
}

function leavesModelHold({ turn, turn_id }: TurnStatePayload): boolean {
  return (
    turn.state === "stopping" ||
    turn.state === "waiting" ||
    (turn.state === "idle" && (turn.ended !== null || turn_id !== null))
  );
}

/**
 * Which session the transcript shows, its events going to `onEvent`. A dropped connection leaves
 * a reply going (the engine client replays what it missed); the session reloads only when it goes
 * stale, when a load failed for want of a connection, or when a run this window isn't showing
 * starts.
 */
export function createOpenSession(
  engine: EngineClient,
  transcript: Transcript,
  onEvent: (event: SessionEvent) => void,
  copies: ChatCopies | null = null,
) {
  const { $chat, update } = transcript;
  let generation = 0;
  let stopSessionEvents: (() => void) | undefined;
  const kept = new Map<string, KeptChat>();
  const keep = () => keepChat(kept, $chat.get());
  let olderComing: number | null = null;
  let readThisVisit = false;
  let newestEnding: ReplyEnding | undefined;
  let newestTurn: TurnStatePayload | undefined;
  let heldReply: ModelHold | undefined;
  let seenThrough: number | undefined;
  let soughtThisVisit = new Map<string, number>();
  const missedCards = new Map<string, Set<string>>();

  const clearHold = () => {
    const previous = heldReply;
    heldReply = undefined;
    if (previous)
      update(({ messages }) => ({ messages: withoutModelHold(messages, previous.replyId) }));
  };

  const loseContinuity = () => {
    newestEnding = undefined;
    clearHold();
  };

  const hear = (event: SessionEvent) => {
    if (seenThrough !== undefined && event.seq > seenThrough + 1) loseContinuity();
    seenThrough = event.seq;
    onEvent(event);
  };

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
    newestEnding = undefined;
    newestTurn = undefined;
    heldReply = undefined;
    seenThrough = undefined;
    soughtThisVisit = new Map();
    stopSessionEvents?.();
    stopSessionEvents = sessionId ? engine.onSession(sessionId, hear) : undefined;
    update(() => ({ sessionId, refreshWhenBack: false, startedFrom: null, ...state }));
  };

  const load = async (sessionId: string, { followingRun = false } = {}) => {
    generation += 1;
    const current = watch();
    if (!followingRun) clearHold();
    update(() => ({ opening: true, refreshWhenBack: false }));
    try {
      const resumed = await engine.request("session.resume", { session_id: sessionId });
      if (!current()) return;
      if (seenThrough !== undefined && resumed.latest_seq > seenThrough) loseContinuity();
      seenThrough = Math.max(seenThrough ?? 0, resumed.latest_seq);
      const inflight =
        followingRun && newestEnding && newestEnding.seq > resumed.latest_seq
          ? null
          : resumed.inflight;
      update(({ messages }) => ({
        messages: withInflight(messages, inflight, transcript.newReply),
      }));
      const history = await pageOf(engine, sessionId, null);
      copies?.write(sessionId, history);
      if (!current()) return;
      update(({ messages, older }) => {
        const earlier = readThisVisit ? shownBefore(messages, history) : [];
        const shown = withHistory(messages, history.messages);
        const hold = heldReply;
        const asked = hold && messages.find((message) => message.id === hold.askId);
        const messageId = hold?.messageId ?? (asked?.role === "rep" ? asked.messageId : null);
        const lastAsk = history.messages.map((message) => message.role).lastIndexOf("rep");
        if (hold && heldOnModel(newestEnding) && history.messages[lastAsk]?.id === messageId) {
          hold.messageId = messageId;
          const last = shown.at(-1);
          const end = last && isStreaming(last) ? shown.length - 1 : shown.length;
          const reply = end - 1 > lastAsk ? shown[end - 1] : undefined;
          if (reply?.role === "atlas") {
            hold.replyId = reply.id;
            shown[end - 1] = { ...reply, status: "error", error: ERRORS.heldOnModel };
          } else {
            shown.splice(end, 0, {
              ...transcript.newReply(),
              id: hold.replyId,
              status: "error",
              error: ERRORS.heldOnModel,
            });
          }
        } else if (hold) {
          heldReply = undefined;
        }
        return {
          opening: false,
          older: earlier.length ? older : (history.older ?? null),
          messages: withNextLooks([...earlier, ...shown], history.next_looks),
        };
      });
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
    showsRun({ ending }: { ending?: ReplyEnding } = {}): boolean {
      const { messages, opening, sessionId } = $chat.get();
      const streaming = messages.find(isStreaming);
      if (ending) {
        newestEnding = ending;
        const task = newestTurn;
        if (heldOnModel(ending)) {
          if (
            task &&
            leavesModelHold(task) &&
            (!streaming || opening || task.turn.state === "stopping")
          ) {
            clearHold();
            return false;
          }
          const asked = messages.filter((message) => message.role === "rep").at(-1);
          const taskId = task && !leavesModelHold(task) ? task.turn_id : null;
          if (asked) {
            const previous = heldReply;
            const sameAsk =
              previous &&
              (previous.askId === asked.id ||
                (asked.messageId !== null && previous.messageId === asked.messageId));
            const sameTask = previous?.taskId === taskId;
            if (streaming || !sameAsk || !sameTask) clearHold();
            heldReply = {
              replyId: streaming?.id ?? heldReply?.replyId ?? transcript.newReply().id,
              askId: asked.id,
              messageId: asked.messageId,
              taskId,
            };
          }
        } else {
          clearHold();
        }
      }
      if (streaming) return true;
      if (!opening && sessionId) void load(sessionId, { followingRun: true });
      return false;
    },
    observeTurn(turn: TurnStatePayload) {
      const { sessionId } = $chat.get();
      if (turn.session_id !== sessionId) return;
      if (newestTurn && turn.built_at < newestTurn.built_at) return;
      newestTurn = turn;
      if (
        heldReply &&
        (leavesModelHold(turn) || (heldReply.taskId !== null && heldReply.taskId !== turn.turn_id))
      )
        clearHold();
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
      clearHold();
      keep();
      switchTo(sessionId, kept.get(sessionId) ?? keptPage(copies?.read(sessionId)));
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
    startNew(from: StartedFrom | null = null) {
      clearHold();
      keep();
      switchTo(null, { messages: [], opening: false, older: null, startedFrom: from });
    },
    /** Follow the engine while the store is observed; returns the way to stop. */
    listen(): () => void {
      update(() => ({ connection: engine.state }));
      const sessionId = $chat.get().sessionId;
      if (sessionId) stopSessionEvents = engine.onSession(sessionId, hear);
      const stopState = engine.onState((connection) => {
        update(() => ({ connection }));
        const { sessionId, refreshWhenBack } = $chat.get();
        if (connection === "open" && refreshWhenBack && sessionId)
          void load(sessionId, { followingRun: true });
      });
      const stopStale = engine.onStale((stale) => {
        if (stale !== $chat.get().sessionId) return;
        loseContinuity();
        seenThrough = undefined;
        void load(stale);
      });
      return () => {
        stopState();
        stopStale();
        stopSessionEvents?.();
      };
    },
  };
}

type KeptChat = Pick<ChatState, "messages" | "older">;

const keptPage = (page: SessionHistoryResult | undefined): KeptChat => ({
  messages: page?.messages.map(fromHistory) ?? [],
  older: page?.older ?? null,
});

function keepChat(kept: Map<string, KeptChat>, chat: ChatState) {
  const { sessionId, opening, messages, older } = chat;
  if (!sessionId || opening) return;
  kept.delete(sessionId);
  kept.set(sessionId, { messages, older });
  const oldest = kept.keys().next();
  if (kept.size > KEPT_CHATS && !oldest.done) kept.delete(oldest.value);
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
