// The chat store's sending: messages, corrections, edits, offline queueing, transient auto-retry,
// resend/delete, and stop, each sent once.
import { cancelQuestionAnswers } from "./question-answers";
import { toast } from "../components/toast";
import type {
  AttachedCard,
  CanvasSelection,
  OnScreen,
  ReviewComment,
  SessionCreateParams,
} from "../../contract/generated";
import { answerOf, type EngineClient, EngineError, NotSentError, reason } from "../api";
import { sleep } from "../lib/timers";
import { type MessageFile, type SentFiles, sendFiles } from "./chat-files";
import { isGone, type OpenSession } from "./chat-session";
import { createOfflineQueue, type OfflineQueue, type QueuedMessage } from "./offline-queue";
import { NotSent, openedChat, submitOnce, Unconfirmed } from "./sent-once";
import type { Turns } from "./turns";
import {
  type ChatState,
  type Correction,
  ERRORS,
  aReplyStreams,
  type RepMessage,
  type Transcript,
  type TranscriptMessage,
} from "./chat-transcript";

const DEFAULT_RETRY_DELAYS_MS: readonly number[] = [250, 750];
const TRANSIENT_ERROR_MESSAGE =
  /timeout|timed out|socket|network|connection|closed|disconnect|offline|econnreset|fetch/i;

interface SendContext {
  engine: EngineClient;
  transcript: Transcript;
  session: OpenSession;
  /** Each chat's turn: a message sent puts it at work, a Stop stopping, until the engine says. */
  turns: Turns;
  /** Offline FIFO queue; defaults to a browser-storage-backed queue. */
  offlineQueue?: OfflineQueue;
  /** Short backoff delays between automatic transient retries. */
  retryDelaysMs?: readonly number[];
  /** The user's message was accepted: which session is newest may have changed. */
  onActivity?: () => void;
  /** A message attached to a result card landed: the card now links to this chat. */
  onCardLinked?: () => void;
  /** A correction Atlas will never read (refused, or it never reached Atlas): its words, to put
   * back in the session's message box. */
  onUnread?: (sessionId: string, text: string) => void;
}

/** What goes with a message besides its words. */
export interface SentWith {
  /** From `sendFiles`. */
  files?: MessageFile[];
  /** What Atlas's window showed, with words said over it, never typed ones. */
  onScreen?: OnScreen;
  /** The part of a Canvas the user picked, which the message is about. */
  selection?: CanvasSelection;
  /** Pinned comments on an open Doc or Canvas to apply in one pass. */
  reviewComments?: ReviewComment[];
  /** The result card attached to this message (Ask Atlas on a card). */
  card?: AttachedCard | null;
}

interface About {
  onScreen?: OnScreen | undefined;
  selection?: CanvasSelection | undefined;
  reviewComments?: ReviewComment[] | undefined;
}

interface Replacement {
  messageId: number;
  before: TranscriptMessage[];
}

interface DeliveryOptions extends About {
  replacement?: Replacement | undefined;
  rawFiles?: File[] | undefined;
  fixedRetryKey?: string | undefined;
  allowNotSentRetry?: boolean | undefined;
  fromQueue?: boolean | undefined;
  giveBack?: (() => void) | undefined;
}

const createdWith = ({ startedFrom }: ChatState): SessionCreateParams =>
  startedFrom
    ? { area: startedFrom.area, ...(startedFrom.starter && { starter: startedFrom.starter }) }
    : {};

const canSend = ({ opening, connection, messages }: ChatState) =>
  !aReplyStreams(messages) && !opening && connection === "open";

const canQueueOffline = ({ opening, connection, messages }: ChatState) =>
  !aReplyStreams(messages) && !opening && connection !== "open";

const canCorrect = ({ opening, connection, sessionId, messages }: ChatState) =>
  aReplyStreams(messages) && !opening && connection === "open" && sessionId !== null;

interface FreshChatOpening {
  stillOnScreen: () => boolean;
  askedAfterTheUserLeaves: boolean;
  gaveUp: AbortController;
  openedAndShownIfStillOnScreen: Promise<{ sessionId: string; shown: boolean }>;
  userLeft: Promise<never>;
}

/**
 * The user stopped a new chat before Atlas opened it, or left it while files waited on it: nothing
 * went, and nothing is wrong.
 */
export class StoppedOpening extends Error {
  constructor(message = "You stopped it before Atlas opened the chat.") {
    super(message);
    this.name = "StoppedOpening";
  }
}

function freshChatOpenings({ engine, transcript, session }: SendContext) {
  let opening: FreshChatOpening | null = null;
  const begin = (): FreshChatOpening => {
    const stillOnScreen = session.watch();
    const gaveUp = new AbortController();
    let leave: (why: StoppedOpening) => void = () => {};
    const userLeft = new Promise<never>((_, reject) => {
      leave = reject;
    });
    userLeft.catch(() => {});
    const stopWatching = transcript.$chat.listen(() => {
      if (stillOnScreen()) return;
      stopWatching();
      const left = new StoppedOpening("You left the chat before Atlas opened it.");
      leave(left);
      if (!started.askedAfterTheUserLeaves) gaveUp.abort(left);
    });
    const stillAsking = () => {
      if (!started.askedAfterTheUserLeaves && !stillOnScreen())
        throw new Error("Another session was opened.");
    };
    const openedAndShownIfStillOnScreen = openedChat(
      engine,
      createdWith(transcript.$chat.get()),
      stillAsking,
      gaveUp.signal,
    ).then((sessionId) => {
      stopWatching();
      const shown = stillOnScreen();
      if (shown) session.switchTo(sessionId);
      return { sessionId, shown };
    });
    const started: FreshChatOpening = {
      stillOnScreen,
      askedAfterTheUserLeaves: false,
      gaveUp,
      openedAndShownIfStillOnScreen,
      userLeft,
    };
    const settled = () => {
      stopWatching();
      if (opening === started) opening = null;
    };
    openedAndShownIfStillOnScreen.then(settled, settled);
    return started;
  };
  const opened = () => {
    if (!opening?.stillOnScreen()) opening = begin();
    return opening;
  };
  return {
    forAMessage(): FreshChatOpening["openedAndShownIfStillOnScreen"] {
      const waitedOn = opened();
      waitedOn.askedAfterTheUserLeaves = true;
      return waitedOn.openedAndShownIfStillOnScreen;
    },
    async forFiles(): Promise<string> {
      const waitedOn = opened();
      const { sessionId } = await Promise.race([
        waitedOn.openedAndShownIfStillOnScreen,
        waitedOn.userLeft,
      ]);
      return sessionId;
    },
    stop(): boolean {
      if (!opening?.stillOnScreen()) return false;
      opening.gaveUp.abort(new StoppedOpening());
      opening = null;
      return true;
    },
  };
}

interface Sending extends SendContext {
  newChat: ReturnType<typeof freshChatOpenings>;
  queue: OfflineQueue;
  retryDelaysMs: readonly number[];
  failedPayloads: Map<string, QueuedMessage>;
  deletedIds: Set<string>;
}

function isTransientTransportError(error: unknown, allowNotSent = false): boolean {
  if (error instanceof StoppedOpening || error instanceof Unconfirmed) return false;
  if (error instanceof NotSent) return allowNotSent;
  if (error instanceof NotSentError) return true;
  if (error instanceof EngineError) return error.code === null;
  if (error instanceof Error) return TRANSIENT_ERROR_MESSAGE.test(error.message);
  return false;
}

export function createSending(given: SendContext) {
  const queue = given.offlineQueue ?? createOfflineQueue();
  const retryDelaysMs = given.retryDelaysMs ?? DEFAULT_RETRY_DELAYS_MS;
  const failedPayloads = new Map<string, QueuedMessage>();
  const deletedIds = new Set<string>();
  const context: Sending = {
    ...given,
    newChat: freshChatOpenings(given),
    queue,
    retryDelaysMs,
    failedPayloads,
    deletedIds,
  };
  const { engine, transcript, turns } = context;
  const { $chat } = transcript;

  let flushing = false;
  let flushAgain = false;

  const hydrateQueued = (sessionId: string | null) => {
    const queued = queue.list(sessionId);
    if (queued.length === 0) return;
    const { messages } = $chat.get();
    const existingIds = new Set(messages.map((item) => item.id));
    const existingKeys = new Set(
      messages.flatMap((item) => (item.role === "rep" && item.retryKey ? [item.retryKey] : [])),
    );
    const missing = queued
      .filter((entry) => !existingIds.has(entry.localId) && !existingKeys.has(entry.retryKey))
      .map((entry) =>
        transcript.newRepMessage(entry.text, entry.files, entry.card, {
          id: entry.localId,
          retryKey: entry.retryKey,
          delivery: { state: "queued" },
          sentAt: entry.queuedAt,
        }),
      );
    if (missing.length > 0)
      transcript.update((current) => ({ messages: [...current.messages, ...missing] }));
  };

  const flushQueue = async (): Promise<void> => {
    if (flushing) {
      flushAgain = true;
      return;
    }
    flushing = true;
    try {
      do {
        flushAgain = false;
        while (engine.state === "open") {
          const state = $chat.get();
          if (state.opening) break;
          hydrateQueued(state.sessionId);
          const next = queue.peek(state.sessionId);
          if (!next) break;
          if (deletedIds.has(next.localId)) {
            queue.removeByRetryKey(next.retryKey);
            continue;
          }
          const addedReply = !aReplyStreams($chat.get().messages);
          if (addedReply) {
            transcript.update(({ messages }) => ({
              messages: [...messages, transcript.newReply()],
              statusLine: null,
              onCloudComputer: false,
            }));
          }
          const giveBack = next.sessionId ? turns.sent(next.sessionId) : undefined;
          const message: RepMessage = {
            id: next.localId,
            role: "rep",
            text: next.text,
            messageId: null,
            retryKey: next.retryKey,
            compacted: false,
            sentAt: next.queuedAt,
            files: next.files,
            card: next.card,
          };
          const outcome = await submit(context, message, {
            onScreen: next.onScreen,
            selection: next.selection,
            reviewComments: next.reviewComments,
            rawFiles: next.rawFiles,
            fixedRetryKey: next.retryKey,
            allowNotSentRetry: true,
            fromQueue: true,
            giveBack,
          });
          if (outcome === "offline" || outcome === "switched") break;
        }
      } while (flushAgain && engine.state === "open");
    } finally {
      flushing = false;
    }
  };

  return {
    send(text: string, { files = [], card = null, ...about }: SentWith = {}): boolean {
      const prompt = text.trim();
      const hasContent =
        Boolean(prompt) || files.length > 0 || (about.reviewComments?.length ?? 0) > 0;
      const state = $chat.get();
      if (hasContent && state.sessionId && (canSend(state) || canCorrect(state)))
        cancelQuestionAnswers(engine, state.sessionId);
      if (hasContent && state.sessionId && canCorrect(state)) {
        turns.sent(state.sessionId);
        void correct(context, state.sessionId, prompt, files, about);
        return true;
      }
      if (!hasContent) return false;
      if (canQueueOffline(state)) {
        const retryKey = crypto.randomUUID();
        const message = transcript.newRepMessage(prompt, files, card, {
          retryKey,
          delivery: { state: "queued" },
        });
        queue.enqueue(toQueuedMessage(message, retryKey, state.sessionId, about));
        transcript.update(({ messages }) => ({
          messages: [...messages, message],
          attachedCard: null,
          statusLine: null,
          onCloudComputer: false,
        }));
        return true;
      }
      if (!canSend(state)) return false;
      const giveBack = state.sessionId ? turns.sent(state.sessionId) : undefined;
      const message = transcript.newRepMessage(prompt, files, card);
      transcript.update(({ messages }) => ({
        messages: [...messages, message, transcript.newReply()],
        attachedCard: null,
        statusLine: null,
        onCloudComputer: false,
      }));
      void submit(context, message, { ...about, giveBack });
      return true;
    },
    resendMessage(localId: string): boolean {
      const state = $chat.get();
      if (state.opening || aReplyStreams(state.messages)) return false;
      const shown = state.messages.find(
        (item): item is RepMessage =>
          item.role === "rep" && item.id === localId && item.messageId === null,
      );
      if (!shown) return false;
      const stored = failedPayloads.get(localId) ?? queue.getByLocalId(localId);
      const retryKey = shown.retryKey ?? stored?.retryKey ?? crypto.randomUUID();
      const entry: QueuedMessage = {
        localId: shown.id,
        retryKey,
        sessionId: state.sessionId,
        text: stored?.text ?? shown.text,
        files: stored?.files ?? shown.files,
        rawFiles: stored?.rawFiles ?? [],
        card: stored?.card ?? shown.card ?? null,
        onScreen: stored?.onScreen,
        selection: stored?.selection,
        reviewComments: stored?.reviewComments,
        queuedAt: stored?.queuedAt ?? shown.sentAt,
      };
      deletedIds.delete(localId);
      failedPayloads.delete(localId);
      transcript.removeTrailingErrorReply(localId);
      if (state.connection !== "open") {
        queue.enqueue(entry);
        transcript.updateMessage(localId, { retryKey, delivery: { state: "queued" } });
        return true;
      }
      queue.removeByLocalId(localId);
      const giveBack = state.sessionId ? turns.sent(state.sessionId) : undefined;
      transcript.updateMessage(localId, { retryKey, delivery: { state: "retrying", attempt: 1 } });
      transcript.update(({ messages }) => ({
        messages: [...messages, transcript.newReply()],
        statusLine: null,
        onCloudComputer: false,
      }));
      void submit(
        context,
        { ...shown, retryKey },
        {
          onScreen: entry.onScreen,
          selection: entry.selection,
          reviewComments: entry.reviewComments,
          rawFiles: entry.rawFiles,
          fixedRetryKey: retryKey,
          giveBack,
        },
      );
      return true;
    },
    deleteUnsentMessage(localId: string): boolean {
      deletedIds.add(localId);
      const hadQueued = queue.removeByLocalId(localId) !== undefined;
      const hadFailed = failedPayloads.delete(localId);
      const removed = transcript.removeMessage(localId);
      return removed || hadQueued || hadFailed;
    },
    async sendFiles(files: readonly File[]): Promise<SentFiles> {
      const sessionId = await openedSession(context);
      return { sessionId, files: await sendFiles(engine, sessionId, files) };
    },
    edit(id: string, text: string): boolean {
      const at = $chat.get().messages.findIndex((message) => message.id === id);
      return replace(context, at, text.trim());
    },
    regenerate(): boolean {
      const { messages } = $chat.get();
      if (messages.at(-1)?.role !== "atlas") return false;
      const at = messages.map((message) => message.role).lastIndexOf("rep");
      const asked = messages[at];
      return asked?.role === "rep" && replace(context, at, asked.text);
    },
    stop(): false | Promise<boolean> {
      const { sessionId, connection } = $chat.get();
      if (!sessionId) return context.newChat.stop() ? Promise.resolve(true) : false;
      cancelQuestionAnswers(engine, sessionId);
      if (connection !== "open") return false;
      const giveBack = turns.stopAsked(sessionId);
      return engine.once("session.interrupt", { session_id: sessionId }).then(
        () => true,
        () => {
          giveBack();
          return false;
        },
      );
    },
    listen(): () => void {
      const initial = $chat.get();
      if (!initial.opening) hydrateQueued(initial.sessionId);
      if (engine.state === "open" && !initial.opening && queue.size(initial.sessionId) > 0)
        void flushQueue();
      const stopState = engine.onState((connection) => {
        if (connection === "open") void flushQueue();
      });
      const stopChat = $chat.listen((state, oldState) => {
        const sessionChanged = state.sessionId !== oldState?.sessionId;
        const finishedOpening = !state.opening && Boolean(oldState?.opening);
        if ((sessionChanged && !state.opening) || finishedOpening) {
          hydrateQueued(state.sessionId);
          if (state.connection === "open" && queue.size(state.sessionId) > 0) void flushQueue();
        }
      });
      return () => {
        stopState();
        stopChat();
      };
    },
  };
}

async function resolveSessionAndFiles(
  { engine, transcript, session, newChat, queue }: Sending,
  message: RepMessage,
  rawFiles: File[],
  watch: () => boolean,
) {
  let current = watch;
  let asking = current;
  let sessionId = transcript.$chat.get().sessionId;
  if (!sessionId) {
    const opened = await newChat.forAMessage();
    sessionId = opened.sessionId;
    queue.retarget(null, sessionId);
    // The user opened another chat meanwhile: the message still goes to the one made for it,
    // and the window stays where they went.
    if (opened.shown) {
      current = session.watch();
      asking = current;
    } else asking = () => true;
  }
  const uploaded = rawFiles.length > 0 ? await sendFiles(engine, sessionId, rawFiles) : [];
  return { sessionId, current, asking, files: [...message.files, ...uploaded] };
}

function promptParams(
  sessionId: string,
  message: RepMessage,
  files: MessageFile[],
  { replacement, onScreen, selection, reviewComments }: About & { replacement?: Replacement },
) {
  const truncate = replacement && {
    truncate_before_message_id: replacement.messageId,
    confirm_truncate: true,
  };
  return {
    session_id: sessionId,
    text: message.text,
    file_ids: files.flatMap((file) => (file.id ? [file.id] : [])),
    ...truncate,
    ...(onScreen && { on_screen: onScreen }),
    ...(selection && { canvas_selection: selection }),
    ...(reviewComments && reviewComments.length > 0 && { review_comments: reviewComments }),
    ...(message.card && { execution_id: message.card.execution_id }),
  };
}

async function submit(
  context: Sending,
  message: RepMessage,
  options: DeliveryOptions = {},
): Promise<"done" | "offline" | "switched" | "failed"> {
  const {
    replacement,
    onScreen,
    selection,
    reviewComments,
    rawFiles = [],
    fixedRetryKey,
    allowNotSentRetry = false,
    fromQueue = false,
    giveBack,
  } = options;
  const {
    engine,
    transcript,
    session,
    onActivity,
    onCardLinked,
    queue,
    retryDelaysMs,
    failedPayloads,
    deletedIds,
  } = context;
  let current = session.watch();
  let usedKey = fixedRetryKey ?? message.retryKey;
  let targetSessionId = transcript.$chat.get().sessionId;
  let lastError: unknown;
  const maxAttempts = replacement ? 0 : retryDelaysMs.length;

  const about: About = { onScreen, selection, reviewComments };
  const dropDeleted = () => {
    queue.removeByLocalId(message.id);
    if (fromQueue) transcript.removeEmptyStreamingReply();
    giveBack?.();
    return "done" as const;
  };
  const pauseOffline = (retryKey: string) => {
    requeueMessage(
      context,
      toQueuedMessage(message, retryKey, targetSessionId, about, rawFiles),
      giveBack,
    );
    return "offline" as const;
  };

  for (let attempt = 0; attempt <= maxAttempts; attempt += 1) {
    if (deletedIds.has(message.id)) return dropDeleted();
    if (attempt > 0) {
      if (!current()) return "switched";
      const retryKey = usedKey ?? crypto.randomUUID();
      usedKey = retryKey;
      if (engine.state !== "open") return pauseOffline(retryKey);
      transcript.updateMessage(message.id, { retryKey, delivery: { state: "retrying", attempt } });
      await sleep(retryDelaysMs[attempt - 1] ?? 250);
      if (deletedIds.has(message.id)) return dropDeleted();
      if (!current()) return "switched";
      if (engine.state !== "open") return pauseOffline(retryKey);
    }
    try {
      const resolved = await resolveSessionAndFiles(context, message, rawFiles, current);
      current = resolved.current;
      targetSessionId = resolved.sessionId;
      const sent = promptParams(resolved.sessionId, message, resolved.files, {
        ...(replacement ? { replacement } : {}),
        onScreen,
        selection,
        reviewComments,
      });
      const messageId =
        attempt === 0 && fixedRetryKey === undefined
          ? answerOf(
              await engine.command("send a message", sent, (key) => {
                usedKey = key.value;
                transcript.removeUnsentMessage(key.value);
                if (engine.state !== "open") throw new NotSentError();
                return submitOnce(engine, sent, { current: resolved.asking, id: key.value });
              }),
            )
          : await (async () => {
              if (engine.state !== "open") throw new NotSentError();
              return submitOnce(engine, sent, {
                current: resolved.asking,
                id: usedKey ?? crypto.randomUUID(),
              });
            })();
      failedPayloads.delete(message.id);
      queue.removeByLocalId(message.id);
      transcript.updateMessage(message.id, { messageId });
      onActivity?.();
      if (message.card) onCardLinked?.();
      return "done";
    } catch (error) {
      lastError = error;
      if (error instanceof StoppedOpening) {
        transcript.endReply("interrupted", null);
        return "failed";
      }
      if (
        !replacement &&
        engine.state !== "open" &&
        isTransientTransportError(error, allowNotSentRetry) &&
        current()
      ) {
        return pauseOffline(usedKey ?? crypto.randomUUID());
      }
      if (replacement || !isTransientTransportError(error, allowNotSentRetry) || !current()) break;
    }
  }

  queue.removeByLocalId(message.id);
  if (deletedIds.has(message.id)) return "done";
  if (!current()) {
    if (!fromQueue) toast(`${failedWith(lastError)} It was “${clipped(message.text)}”.`);
    return "switched";
  }
  if (isGone(lastError)) session.switchTo(null);
  const said = failedWith(lastError);
  const unchanged =
    fromQueue ||
    lastError instanceof NotSent ||
    lastError instanceof NotSentError ||
    (lastError instanceof EngineError && lastError.code !== null);
  if (unchanged) giveBack?.();
  if (replacement && unchanged) {
    transcript.update(() => ({ messages: replacement.before }));
    transcript.sayFailed(said);
    return "failed";
  }
  const payloadKey =
    (lastError instanceof NotSent ? lastError.clientId : (usedKey ?? message.retryKey)) ??
    crypto.randomUUID();
  failedPayloads.set(
    message.id,
    toQueuedMessage(message, payloadKey, targetSessionId, about, rawFiles),
  );
  transcript.updateMessage(message.id, {
    retryKey: payloadKey,
    delivery: { state: "failed", error: said },
  });
  const streaming = transcript.$chat
    .get()
    .messages.find((item) => item.role === "atlas" && item.status === "streaming");
  if (streaming && streaming.role === "atlas" && streaming.parts.length > 0) {
    transcript.endReply("error", said);
  } else {
    transcript.removeEmptyStreamingReply();
  }
  return "failed";
}

function toQueuedMessage(
  message: RepMessage,
  retryKey: string,
  sessionId: string | null,
  about: About,
  rawFiles: File[] = [],
): QueuedMessage {
  return {
    localId: message.id,
    retryKey,
    sessionId,
    text: message.text,
    files: message.files,
    rawFiles,
    card: message.card ?? null,
    onScreen: about.onScreen,
    selection: about.selection,
    reviewComments: about.reviewComments,
    queuedAt: message.sentAt,
  };
}

function requeueMessage(
  { queue, transcript }: Sending,
  entry: QueuedMessage,
  giveBack?: (() => void) | undefined,
) {
  queue.enqueue(entry);
  transcript.updateMessage(entry.localId, {
    retryKey: entry.retryKey,
    delivery: { state: "queued" },
  });
  transcript.removeEmptyStreamingReply();
  giveBack?.();
}

async function openedSession({ transcript, newChat }: Sending): Promise<string> {
  const open = transcript.$chat.get().sessionId;
  if (open) return open;
  return newChat.forFiles();
}

async function correct(
  { engine, transcript, session, onUnread }: SendContext,
  sessionId: string,
  text: string,
  files: MessageFile[],
  { onScreen, selection, reviewComments }: About,
) {
  const correction = transcript.newCorrection(text, files);
  transcript.updateReply((reply) => ({ parts: [...reply.parts, correction], note: null }));
  const current = session.watch();
  const unsure = (error: unknown) =>
    transcript.updateCorrection(correction.id, {
      problem: { kind: "uncertain", message: ERRORS.uncertain(reason(error)) },
    });
  const sent = {
    session_id: sessionId,
    text,
    ...(files.length > 0 && { file_ids: files.flatMap((file) => (file.id ? [file.id] : [])) }),
    ...(onScreen && { on_screen: onScreen }),
    ...(selection && { canvas_selection: selection }),
    ...(reviewComments && reviewComments.length > 0 && { review_comments: reviewComments }),
  };
  try {
    const message_id = answerOf(
      await engine.command("correct a run", sent, (key) => {
        transcript.removeUnsentCorrection(key.value);
        return submitOnce(engine, sent, { current, unsure, waitForRun: true, id: key.value });
      }),
    );
    if (current())
      transcript.updateCorrection(correction.id, { messageId: message_id, problem: null });
  } catch (error) {
    const problem = problemOf(error);
    if (problem.kind !== "uncertain") onUnread?.(sessionId, text);
    if (!current()) return;
    transcript.updateCorrection(correction.id, { problem });
  }
}

function problemOf(error: unknown): NonNullable<Correction["problem"]> {
  if (error instanceof NotSent)
    return { kind: "unsent", message: ERRORS.notSent, retryKey: error.clientId };
  if (error instanceof NotSentError) return { kind: "unsent", message: ERRORS.notSent };
  if (error instanceof EngineError && error.code !== null)
    return { kind: "refused", message: failedWith(error) };
  return { kind: "uncertain", message: failedWith(error) };
}

const QUOTED = 80;

const clipped = (text: string) => (text.length > QUOTED ? `${text.slice(0, QUOTED - 1)}…` : text);

const failedWith = (error: unknown) =>
  error instanceof NotSent || error instanceof NotSentError
    ? ERRORS.notSent
    : error instanceof Unconfirmed
      ? ERRORS.unconfirmed(reason(error.cause))
      : isGone(error)
        ? ERRORS.gone
        : error instanceof EngineError && error.code !== null
          ? ERRORS.refused(reason(error))
          : ERRORS.uncertain(reason(error));

function replace(context: Sending, at: number, text: string): boolean {
  const { transcript } = context;
  const state = transcript.$chat.get();
  const replaced = state.messages[at];
  if (!text || !canSend(state) || !state.sessionId) return false;
  if (replaced?.role !== "rep" || replaced.messageId === null) return false;
  cancelQuestionAnswers(context.engine, state.sessionId);
  const giveBack = context.turns.sent(state.sessionId);
  const message = transcript.newRepMessage(text, replaced.files, replaced.card ?? null);
  const before = state.messages;
  transcript.update(() => ({
    messages: [...before.slice(0, at), message, transcript.newReply()],
    statusLine: null,
    onCloudComputer: false,
  }));
  void submit(context, message, {
    replacement: { messageId: replaced.messageId, before },
    giveBack,
  });
  return true;
}
