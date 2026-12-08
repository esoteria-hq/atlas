// The chat store's sending: a message, a correction, an edit or regenerate, and a stop, each sent
// once.
import { cancelQuestionAnswers } from "./question-answers";
import { toast } from "../components/toast";
import type { CanvasSelection, OnScreen, SessionCreateParams } from "../../contract/generated";
import { answerOf, type EngineClient, EngineError, NotSentError, reason } from "../api";
import { type MessageFile, type SentFiles, sendFiles } from "./chat-files";
import { isGone, type OpenSession } from "./chat-session";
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

interface SendContext {
  engine: EngineClient;
  transcript: Transcript;
  session: OpenSession;
  /** Each chat's turn: a message sent puts it at work, a Stop stopping, until the engine says. */
  turns: Turns;
  /** The user's message was accepted: which session is newest may have changed. */
  onActivity?: () => void;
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
}

type About = Pick<SentWith, "onScreen" | "selection">;

interface Replacement {
  messageId: number;
  before: TranscriptMessage[];
}

/** What opening a fresh chat's session tells Atlas: the area page it was started from, if any. */
const createdWith = ({ startedFrom }: ChatState): SessionCreateParams =>
  startedFrom
    ? { area: startedFrom.area, ...(startedFrom.starter && { starter: startedFrom.starter }) }
    : {};

/** Nothing stops the user from sending: connected, the session loaded, no run's reply streaming. */
const canSend = ({ opening, connection, messages }: ChatState) =>
  !aReplyStreams(messages) && !opening && connection === "open";

const canCorrect = ({ opening, connection, sessionId, messages }: ChatState) =>
  aReplyStreams(messages) && !opening && connection === "open" && sessionId !== null;

/** A new chat Atlas is opening for the fresh chat on screen. Everything sent to that fresh chat
 * before Atlas says the id waits on this one, so it opens once. */
interface Opening {
  /** The fresh chat it opens for is still on screen. */
  here: () => boolean;
  /** A message waits on it, so it is asked for even after the user leaves. */
  holds: { message: boolean };
  gaveUp: AbortController;
  /** Its id, and whether the user stayed, in which case the window now shows it. */
  opened: Promise<{ sessionId: string; stayed: boolean }>;
}

/** What waits on a new chat whose opening the user stopped is given up with this. */
class StoppedOpening extends Error {
  constructor() {
    super("You stopped it before Atlas opened the chat.");
    this.name = "StoppedOpening";
  }
}

function newChats({ engine, transcript, session }: SendContext) {
  let opening: Opening | null = null;
  const begin = (): Opening => {
    const here = session.watch();
    const holds = { message: false };
    const gaveUp = new AbortController();
    const stillAsking = () => {
      if (!holds.message && !here()) throw new Error("Another session was opened.");
    };
    const opened = openedChat(
      engine,
      createdWith(transcript.$chat.get()),
      stillAsking,
      gaveUp.signal,
    ).then((sessionId) => {
      const stayed = here();
      if (stayed) session.switchTo(sessionId);
      return { sessionId, stayed };
    });
    const started = { here, holds, gaveUp, opened };
    const settled = () => {
      if (opening === started) opening = null;
    };
    opened.then(settled, settled);
    return started;
  };
  return {
    /** The fresh chat on screen's id once Atlas opens it; `message` when a message waits on it. */
    open(message: boolean): Opening["opened"] {
      if (!opening?.here()) opening = begin();
      opening.holds.message ||= message;
      return opening.opened;
    },
    /** Give up the new chat opening for the fresh chat on screen; false when none is. */
    stop(): boolean {
      if (!opening?.here()) return false;
      opening.gaveUp.abort(new StoppedOpening());
      opening = null;
      return true;
    },
  };
}

type Sending = SendContext & { newChat: ReturnType<typeof newChats> };

export function createSending(given: SendContext) {
  const context: Sending = { ...given, newChat: newChats(given) };
  const { engine, transcript, turns } = context;
  const { $chat } = transcript;
  return {
    send(text: string, { files = [], ...about }: SentWith = {}): boolean {
      const prompt = text.trim();
      const state = $chat.get();
      if (prompt && state.sessionId && (canSend(state) || canCorrect(state)))
        cancelQuestionAnswers(engine, state.sessionId);
      if (prompt && state.sessionId && canCorrect(state)) {
        turns.sent(state.sessionId);
        void correct(context, state.sessionId, prompt, files, about);
        return true;
      }
      if (!prompt || !canSend(state)) return false;
      const giveBack = state.sessionId ? turns.sent(state.sessionId) : undefined;
      const message = transcript.newRepMessage(prompt, files);
      transcript.update(({ messages }) => ({
        messages: [...messages, message, transcript.newReply()],
      }));
      void submit(context, message, { ...about, giveBack });
      return true;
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
  };
}

async function submit(
  { engine, transcript, session, onActivity, newChat }: Sending,
  message: RepMessage,
  {
    replacement,
    onScreen,
    selection,
    giveBack,
  }: About & { replacement?: Replacement; giveBack?: () => void } = {},
) {
  let current = session.watch();
  let asking = current;
  try {
    let sessionId = transcript.$chat.get().sessionId;
    if (!sessionId) {
      const opened = await newChat.open(true);
      sessionId = opened.sessionId;
      // The user opened another chat meanwhile: the message still goes to the one made for it,
      // and the window stays where they went.
      if (opened.stayed) {
        current = session.watch();
        asking = current;
      } else asking = () => true;
    }
    const truncate = replacement && {
      truncate_before_message_id: replacement.messageId,
      confirm_truncate: true,
    };
    const sent = {
      session_id: sessionId,
      text: message.text,
      file_ids: message.files.flatMap((file) => (file.id ? [file.id] : [])),
      ...truncate,
      ...(onScreen && { on_screen: onScreen }),
      ...(selection && { canvas_selection: selection }),
    };
    const message_id = answerOf(
      await engine.command("send a message", sent, (key) =>
        submitOnce(engine, sent, { current: asking, id: key.value }),
      ),
    );
    transcript.update(({ messages }) => ({
      messages: messages.map((shown) =>
        shown.role === "rep" && shown.id === message.id
          ? { ...shown, messageId: message_id }
          : shown,
      ),
    }));
    onActivity?.();
  } catch (error) {
    if (error instanceof StoppedOpening) {
      transcript.endReply("interrupted", null);
      return;
    }
    if (!current()) {
      toast(`${failedWith(error)} It was “${clipped(message.text)}”.`);
      return;
    }
    if (isGone(error)) session.switchTo(null);
    const said = failedWith(error);
    const unchanged =
      error instanceof NotSent ||
      error instanceof NotSentError ||
      (error instanceof EngineError && error.code !== null);
    if (unchanged) giveBack?.();
    if (replacement && unchanged) {
      transcript.update(() => ({ messages: replacement.before }));
      transcript.sayFailed(said);
      return;
    }
    transcript.endReply("error", said);
  }
}

async function openedSession({ transcript, newChat }: Sending): Promise<string> {
  const open = transcript.$chat.get().sessionId;
  if (open) return open;
  const { sessionId, stayed } = await newChat.open(false);
  if (!stayed) throw new Error("Another session was opened.");
  return sessionId;
}

async function correct(
  { engine, transcript, session, onUnread }: SendContext,
  sessionId: string,
  text: string,
  files: MessageFile[],
  { onScreen, selection }: About,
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
  };
  try {
    const message_id = answerOf(
      await engine.command("correct a run", sent, (key) =>
        submitOnce(engine, sent, { current, unsure, waitForRun: true, id: key.value }),
      ),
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
  if (error instanceof NotSent || error instanceof NotSentError)
    return { kind: "unsent", message: ERRORS.notSent };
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
  const message = transcript.newRepMessage(text, replaced.files);
  const before = state.messages;
  transcript.update(() => ({
    messages: [...before.slice(0, at), message, transcript.newReply()],
  }));
  void submit(context, message, {
    replacement: { messageId: replaced.messageId, before },
    giveBack,
  });
  return true;
}
