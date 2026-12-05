// The chat store's sending: the rep's message (opening a session for the first one) with the files
// sent ahead of it, a correction while a run is going (with its files too), an edit or regenerate
// in place of an earlier message (with its files), and a stop. Each message is sent once (`sent-once.ts`): one whose
// answer the connection lost shows as sent or not sent once the engine says, never as refused.
import { cancelQuestionAnswers } from "./question-answers";
import { toast } from "../components/toast";
import type { CanvasSelection, OnScreen, SessionCreateParams } from "../../contract/generated";
import { answerOf, type EngineClient, EngineError, NotSentError, reason } from "../api";
import { type MessageFile, type SentFiles, sendFiles } from "./chat-files";
import { isGone, type OpenSession } from "./chat-session";
import { NotSent, submitOnce, Unconfirmed } from "./sent-once";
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

/** What sending works through. */
interface SendContext {
  engine: EngineClient;
  transcript: Transcript;
  session: OpenSession;
  /** Each chat's turn: a message sent puts it at work, a Stop stopping, until the engine says. */
  turns: Turns;
  /** The rep's message was accepted: which session is newest may have changed. */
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

/** What the message is about besides its words. */
type About = Pick<SentWith, "onScreen" | "selection">;

/** An edit or regenerate: the stored message it replaces, and the transcript before it. */
interface Replacement {
  messageId: number;
  before: TranscriptMessage[];
}

/** Opening the session a first message goes in is a new chat each time, never one opened before:
 * a key of its own. The message's own id keeps it from running twice. */
const NEW_CHAT = { fresh: true } as const;

/** What opening a fresh chat's session tells Atlas: the area page it was started from, if any. */
const createdWith = ({ startedFrom }: ChatState): SessionCreateParams =>
  startedFrom
    ? { area: startedFrom.area, ...(startedFrom.starter && { starter: startedFrom.starter }) }
    : {};

/** Nothing stops the user from sending: connected, the session loaded, no run's reply streaming. */
const canSend = ({ opening, connection, messages }: ChatState) =>
  !aReplyStreams(messages) && !opening && connection === "open";

/** A correction can go: a run is going in the open session and its reply is on screen. */
const canCorrect = ({ opening, connection, sessionId, messages }: ChatState) =>
  aReplyStreams(messages) && !opening && connection === "open" && sessionId !== null;

/** The rep's actions on the open session's conversation, as `Chat` documents them. */
export function createSending(context: SendContext) {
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
      if (!sessionId || connection !== "open") return false;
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

/** Send the rep's message, the newest in the transcript; for an edit, in place of another. */
async function submit(
  { engine, transcript, session, onActivity }: SendContext,
  message: RepMessage,
  {
    replacement,
    onScreen,
    selection,
    giveBack,
  }: About & { replacement?: Replacement; giveBack?: () => void } = {},
) {
  let current = session.watch();
  /** Whether a lost answer is still asked about: while the user is on the chat, and always for
   * the chat made for this message after they left it. */
  let asking = current;
  try {
    let sessionId = transcript.$chat.get().sessionId;
    if (!sessionId) {
      sessionId = (
        await engine.once("session.create", createdWith(transcript.$chat.get()), NEW_CHAT)
      ).session_id;
      // The user opened another chat meanwhile: the message still goes to the one made for it,
      // and the window stays where they went.
      if (current()) {
        session.switchTo(sessionId);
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
    // Under the intent's key: sent again after Atlas said it never had it, it goes under the
    // same id, so the first arriving late doesn't run it twice.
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
    // A failure for a chat the user has since left belongs to no transcript on screen: a toast
    // says it, with the words, which are nowhere else.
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
    // Refused, or never had: no run started, so nothing is at work for it.
    if (unchanged) giveBack?.();
    if (replacement && unchanged) {
      // The engine refused the edit, or never had it, and changed nothing: the transcript goes back.
      transcript.update(() => ({ messages: replacement.before }));
      transcript.sayFailed(said);
      return;
    }
    transcript.endReply("error", said);
  }
}

/** The open session's id, opening one first when the rep hasn't sent anything yet. Rejects when
 * the engine refuses, or the rep opened another session meanwhile. */
async function openedSession({ engine, transcript, session }: SendContext): Promise<string> {
  const open = transcript.$chat.get().sessionId;
  if (open) return open;
  const current = session.watch();
  const { session_id } = await engine.once(
    "session.create",
    createdWith(transcript.$chat.get()),
    NEW_CHAT,
  );
  if (!current()) throw new Error("Another session was opened.");
  session.switchTo(session_id);
  return session_id;
}

/** Hand the run going the user's correction with its files; it shows in the reply at once. One
 * Atlas will never read stays there with why, and its words go back in the message box. */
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
    // Its words go back even when the user has left the chat: the box is kept per session.
    if (problem.kind !== "uncertain") onUnread?.(sessionId, text);
    if (!current()) return;
    transcript.updateCorrection(correction.id, { problem });
  }
}

/** A correction's problem: not sent, refused only when the engine said so, otherwise unknown. */
function problemOf(error: unknown): NonNullable<Correction["problem"]> {
  if (error instanceof NotSent || error instanceof NotSentError)
    return { kind: "unsent", message: ERRORS.notSent };
  if (error instanceof EngineError && error.code !== null)
    return { kind: "refused", message: failedWith(error) };
  return { kind: "uncertain", message: failedWith(error) };
}

/** How much of a message a toast quotes. */
const QUOTED = 80;

const clipped = (text: string) => (text.length > QUOTED ? `${text.slice(0, QUOTED - 1)}…` : text);

/** Why the user's message didn't go, in their words: refused only when the engine said so. */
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

/** Edit and regenerate: send `text` in place of the rep's message at `at` and all after it. */
function replace(context: SendContext, at: number, text: string): boolean {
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
