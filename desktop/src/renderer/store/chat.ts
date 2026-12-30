// Chat in the orb: the open session, its runs, and what the user sends, edits, stops, decides and
// rates.
import { computed, onMount, type ReadableAtom } from "nanostores";
import type {
  ApprovalCard,
  ApprovalDecision,
  AttachedCard,
  DecisionBy,
  Effort,
  RunStatus,
} from "../../contract/generated";
import type { EngineClient } from "../api";
import type { ChatCopies } from "../api/chat-pages";
import { type CardEdits, cardDecisions } from "./chat-cards";
import type { SpokenDecide } from "../../shared/spoken-rule";
import type { DraftSubmission } from "./card-drafts";
import type { SentFiles } from "./chat-files";
import { type RateRequest, replyRatings } from "./chat-rating";
import { runEventListener } from "./chat-run-events";
import { createSending, type SentWith } from "./chat-send";
import { createOpenSession, type NewChatOptions, type SessionListRef } from "./chat-session";
import { type ChatState, createTranscript, type StartedFrom } from "./chat-transcript";
import type { OfflineQueue } from "./offline-queue";
import { type ChatTurn, createTurns } from "./turns";

export type {
  Comeback,
  CardPart,
  ChatState,
  Correction,
  DeliveryState,
  RepMessage,
  Reply,
  ReplyPart,
  ReplyText,
  SentMessage,
  StartedFrom,
  ToolStep,
  TranscriptMessage,
} from "./chat-transcript";
export type { CardEdits } from "./chat-cards";
export type { MessageFile, SentFiles } from "./chat-files";
export type { SentWith } from "./chat-send";
export { StoppedOpening } from "./chat-send";

export interface Chat {
  readonly $chat: ReadableAtom<ChatState>;
  /** The open chat's session id alone, so the rail doesn't redraw on every streamed delta. */
  readonly $sessionId: ReadableAtom<string | null>;
  /** Each chat's turn as the engine says it, by session id (`turns.ts`: `turnOf` reads one). */
  readonly $turns: ReadableAtom<ReadonlyMap<string, ChatTurn>>;
  /** An answer to what Atlas waited on is on its way (`turns.ts`: `goesOn`). */
  goesOn(sessionId: string): () => void;
  /**
   * Send the user's message, opening the session first if there is none. While a run is going it
   * is a correction that the run takes in. While offline (not opening, no reply streaming) it
   * queues the message for automatic FIFO flush on reconnect. Returns false when it can't go now.
   */
  send(text: string, sentWith?: SentWith): boolean;
  /** Retry sending a queued or failed local message under its preserved retryKey. */
  resendMessage(localId: string): boolean;
  /** Discard a queued or failed local message from the transcript and offline queue. */
  deleteUnsentMessage(localId: string): boolean;
  /**
   * Send files ahead of the user's next message, opening the session first if there is none.
   * Answers the session they went to, which only their message may go to. Rejects with the
   * engine's refusal of any of them, and with a `StoppedOpening` at once when the user stops the
   * new chat they open, or leaves it, before Atlas opens it.
   */
  sendFiles(files: readonly File[]): Promise<SentFiles>;
  /**
   * Send `text` in place of the user's message `id`: it and everything after it leave the
   * conversation. Returns false and does nothing when it can't go now (as for send, or the engine
   * doesn't have that message yet).
   */
  edit(id: string, text: string): boolean;
  /**
   * Ask the user's last message again, in place of the reply after it; false when it can't go now.
   */
  regenerate(): boolean;
  /**
   * Stop the open chat's turn: its run (the reply keeps what Atlas wrote and ends marked
   * interrupted when the engine says so) or its job between runs. The turn shows stopping while
   * the Stop is on its way. False and nothing sent with no session open or no connection;
   * otherwise whether the engine took the stop. A stop that doesn't get through (false) gives the
   * turn back as it stands. A first message still waiting for Atlas to open its new chat is given
   * up at once, with or without a connection: its reply ends stopped and it is never sent.
   */
  stop(): false | Promise<boolean>;
  /** Show a stored session's newest messages and attach to it, so sending continues it. The
   * session already open stays as it is, unless Atlas is out of reach: then, like any chat
   * opened then, it says it may be out of date and reads again once the connection is back. */
  open(sessionId: string): void;
  /** Bind this empty chat to a newly created live session before its first stored message. */
  attach(sessionId: string): void;
  /** Reload only if this is still the current chat, after an externally answered question. */
  reload(sessionId: string): void;
  /** Leave the open session for a fresh one; the engine hears of it with its first message, and
   * of the area page it was started `from` or the result `card` attached to it, if any. */
  startNew(from?: StartedFrom | null, card?: AttachedCard | null, options?: NewChatOptions): void;
  /** Set per-chat model and reasoning effort overrides; updates locally and persists via
   * `session.set_model` when a session already exists; false when the engine didn't take them. */
  setModel(modelOverride: string | null, effortOverride: Effort | null): Promise<boolean>;
  /** Detach any result card waiting on a fresh chat's composer. */
  detachCard(): void;
  /** Load the open session's messages before those shown (`ChatState.older`). */
  showOlder(): Promise<void>;
  /** Read the open chat's earlier pages for its waiting cards (by key) not among what it shows,
   * a page at a time, as far as a card is looked for (`chat-session.ts`). */
  readEarlierFor(cards: readonly string[]): Promise<void>;
  /** The user's thumbs on a reply: shown at once, and taken back if the engine refuses them. */
  rate(request: RateRequest): Promise<void>;
  /** The user's Approve (with any edits) or Dismiss on an approval card in the transcript: the card
   * as the engine answered, null when it refused. */
  decide(
    cardId: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    edits?: CardEdits,
    expectedRevision?: number,
    decisionId?: string,
    draft?: DraftSubmission,
    allowRecipients?: boolean,
    spoken?: SpokenDecide,
  ): Promise<ApprovalCard | null>;
}

export interface ChatOptions {
  /** The user's message was accepted or a reply ended: which session is newest may have changed. */
  onActivity?: (ended?: RunStatus) => void;
  /** A message attached to a result card landed: refresh cards so Open chat appears. */
  onCardLinked?: () => void;
  /** Each chat's kept newest page: a chat opens with it at once, and each load writes it. */
  copies?: ChatCopies;
  /** A message sent while Atlas worked that it will never read: its words, for the box. */
  onUnread?: (sessionId: string, text: string) => void;
  /** Optional offline queue instance; defaults to the browser-backed offline queue. */
  offlineQueue?: OfflineQueue;
  /** Backoff delays (ms) between automatic transient retries. */
  retryDelaysMs?: readonly number[];
  /** Session list store so opening a session reads its chat_mode/model/effort and stays synced. */
  sessions?: SessionListRef;
}

/** The chat store over one engine connection. It listens to the engine only while observed. */
export function createChat(
  engine: EngineClient,
  {
    onActivity,
    onCardLinked,
    copies,
    onUnread,
    offlineQueue,
    retryDelaysMs,
    sessions,
  }: ChatOptions = {},
): Chat {
  const transcript = createTranscript(engine.state);
  const turns = createTurns((heard) =>
    engine.onProfileEvent("turn.state", ({ payload }) => heard(payload)),
  );
  const session = createOpenSession(
    engine,
    transcript,
    (event) => onRunEvent(event),
    copies,
    sessions,
  );
  const onRunEvent = runEventListener(transcript, session, onActivity);
  const {
    send,
    resendMessage,
    deleteUnsentMessage,
    sendFiles,
    edit,
    regenerate,
    stop,
    listen: listenSending,
  } = createSending({
    engine,
    transcript,
    session,
    turns,
    ...(offlineQueue ? { offlineQueue } : {}),
    ...(retryDelaysMs ? { retryDelaysMs } : {}),
    ...(onActivity ? { onActivity } : {}),
    ...(onCardLinked ? { onCardLinked } : {}),
    ...(onUnread ? { onUnread } : {}),
  });
  onMount(transcript.$chat, () => {
    const stopFlushOnState = engine.onState((connection) => {
      if (connection !== "open") onRunEvent.flush();
    });
    const stopFlushOnStale = engine.onStale(() => onRunEvent.flush());
    const stopSession = session.listen();
    const stopTurns = turns.listen();
    const stopSending = listenSending();
    return () => {
      onRunEvent.cancel();
      stopFlushOnState();
      stopFlushOnStale();
      stopSending();
      stopSession();
      stopTurns();
    };
  });
  const $sessionId = computed(transcript.$chat, (chat) => chat.sessionId);
  return {
    $chat: transcript.$chat,
    $sessionId,
    $turns: turns.$turns,
    goesOn: turns.goesOn,
    send: (text, sentWith) => {
      onRunEvent.flush();
      return send(text, sentWith);
    },
    resendMessage,
    deleteUnsentMessage,
    sendFiles,
    edit: (id, text) => {
      onRunEvent.flush();
      return edit(id, text);
    },
    regenerate: () => {
      onRunEvent.flush();
      return regenerate();
    },
    stop: () => {
      onRunEvent.flush();
      return stop();
    },
    open: (sessionId) => {
      onRunEvent.flush();
      session.open(sessionId);
    },
    attach: (sessionId) => {
      onRunEvent.flush();
      session.switchTo(sessionId);
    },
    reload: (sessionId) => {
      onRunEvent.flush();
      session.reload(sessionId);
    },
    startNew: (from, card, options) => {
      onRunEvent.flush();
      session.startNew(from, card, options);
    },
    setModel: session.setModel,
    detachCard: session.detachCard,
    showOlder: () => {
      onRunEvent.flush();
      return session.showOlder();
    },
    readEarlierFor: (cards) => {
      onRunEvent.flush();
      return session.readEarlierFor(cards);
    },
    decide: cardDecisions(engine, transcript),
    rate: replyRatings(engine, transcript),
  };
}
