// The chat store's open session: following its events, opening a stored one (`session.resume`,
// then `session.history`; one the rep left lately shows as they left it until then, else as its
// kept page last showed it), starting a fresh one, and reloading it when it goes stale.
import {
  RPC_ERROR_CODES,
  type SessionEvent,
  type SessionHistoryResult,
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

/** How many chats the window keeps as they were left, to show at once on going back. */
const KEPT_CHATS = 20;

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
  /** Bumped whenever the open session changes or reloads, so older work for it gives up. */
  let generation = 0;
  let stopSessionEvents: (() => void) | undefined;
  /** Each chat as the user last left it, newest last: going back shows it while it reloads. */
  const kept = new Map<string, KeptChat>();
  const keep = () => keepChat(kept, $chat.get());
  /** The earlier page being read, by the message it ends before: asked for again while it comes
   * (a second press, a card waiting further up), it is read once. */
  let olderComing: number | null = null;
  /** The open session was read since it opened: reading it again keeps all it shows, as the
   * newest page moves on past messages the user saw (they kept talking, Atlas spoke). */
  let readThisVisit = false;
  /** Waiting cards the open chat read earlier pages for this visit, by key, with how many. */
  let soughtThisVisit = new Map<string, number>();
  /** Per chat, the waiting cards not found within `CARD_PAGES` earlier pages, for this window:
   * never looked for again. */
  const missedCards = new Map<string, Set<string>>();

  /** A check that the open session is as it is now: false once the rep leaves it or it reloads. */
  const watch = () => {
    const mine = generation;
    return () => mine === generation;
  };

  /** The page before those shown, read once however often it is asked for while it comes. */
  const showOlderOnce = async (): Promise<void> => {
    const { older } = $chat.get();
    if (older === null || older === olderComing) return;
    olderComing = older;
    await showOlder(engine, transcript, watch);
    olderComing = null;
  };

  /** Make `sessionId` (or no session) the open one: follow its events, drop work for the last. */
  const switchTo = (sessionId: string | null, state: Partial<ChatState> = {}) => {
    generation += 1;
    readThisVisit = false;
    soughtThisVisit = new Map();
    stopSessionEvents?.();
    stopSessionEvents = sessionId ? engine.onSession(sessionId, onEvent) : undefined;
    update(() => ({ sessionId, refreshWhenBack: false, startedFrom: null, ...state }));
  };

  /** Attach to the open session and show what the engine stored of it, plus a reply still going. */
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
        // For want of a connection: it loads again once one is back.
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
        // It can't be read again for want of a connection, as a load would find.
        if (engine.state !== "open") update(() => ({ refreshWhenBack: true }));
        return;
      }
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
      keep();
      switchTo(null, { messages: [], opening: false, older: null, startedFrom: from });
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
      return () => {
        stopState();
        stopStale();
        stopSessionEvents?.();
      };
    },
  };
}

type KeptChat = Pick<ChatState, "messages" | "older">;

/** A chat as its kept page shows it, or empty with none; whether a run is going waits for the
 * engine. */
const keptPage = (page: SessionHistoryResult | undefined): KeptChat => ({
  messages: page?.messages.map(fromHistory) ?? [],
  older: page?.older ?? null,
});

/** Keep the open chat as it is now, unless it is still opening (then it shows only part); the
 * oldest goes past KEPT_CHATS. */
function keepChat(kept: Map<string, KeptChat>, chat: ChatState) {
  const { sessionId, opening, messages, older } = chat;
  if (!sessionId || opening) return;
  kept.delete(sessionId);
  kept.set(sessionId, { messages, older });
  const oldest = kept.keys().next();
  if (kept.size > KEPT_CHATS && !oldest.done) kept.delete(oldest.value);
}

/** Attach to `sessionId` and show what the engine stored of it, plus a reply still going, while
 * `current` holds. Throws what the engine refused. */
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

/** What the transcript shows from before the first message of the newest page just read: kept
 * when the chat is read again this visit, so nothing the user saw goes (the turns the page moved
 * past as they talked, the earlier pages they brought in). It ends at the first message the page
 * holds: one stored at or after the page's first, the user's message not stored yet, or the
 * reply streaming. A message drawn live between stored ones answers one before it, so it is
 * earlier too. A chat opened from what it last showed (the page copy, or as the user left it)
 * takes its first page whole instead, so nothing older than this window's own reads stays. */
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

/** The id the engine stored a message under; null for one drawn live and not read back. */
const storedIdOf = (message: TranscriptMessage): number | null =>
  message.role === "rep"
    ? message.messageId
    : message.id.startsWith("s")
      ? Number(message.id.slice(1))
      : null;

/** How many earlier pages a chat reads for a waiting card it doesn't show: one page of
 * OLDER_TURNS above the newest NEWEST_TURNS reaches further up than the 100 turns a chat first
 * read before it opened on its newest page, so no card the user could reach then is lost. */
const CARD_PAGES = 1;

/** A page of a stored session: its newest NEWEST_TURNS turns, or the OLDER_TURNS before
 * `before`. */
const pageOf = (engine: EngineClient, sessionId: string, before: number | null) =>
  engine.request("session.history", {
    session_id: sessionId,
    turns: before === null ? NEWEST_TURNS : OLDER_TURNS,
    before,
  });

/** Put the page before the open session's first loaded message ahead of it. */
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
