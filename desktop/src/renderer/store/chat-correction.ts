// Corrections sent while a run is going, and the plain words for a failed send.
import type { CanvasSelection, OnScreen, ReviewComment } from "../../contract/generated";
import { answerOf, type EngineClient, EngineError, NotSentError, reason } from "../api";
import type { MessageFile } from "./chat-files";
import { isGone, type OpenSession } from "./chat-session";
import { type Correction, ERRORS, type Transcript } from "./chat-transcript";
import { NotSent, submitOnce, Unconfirmed } from "./sent-once";

interface CorrectionAbout {
  onScreen?: OnScreen | undefined;
  selection?: CanvasSelection | undefined;
  reviewComments?: ReviewComment[] | undefined;
}

interface CorrectionContext {
  engine: EngineClient;
  transcript: Transcript;
  session: OpenSession;
  onUnread?: ((sessionId: string, text: string) => void) | undefined;
}

export async function correct(
  { engine, transcript, session, onUnread }: CorrectionContext,
  sessionId: string,
  text: string,
  files: MessageFile[],
  { onScreen, selection, reviewComments }: CorrectionAbout,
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

export const clipped = (text: string) =>
  text.length > QUOTED ? `${text.slice(0, QUOTED - 1)}…` : text;

export const failedWith = (error: unknown) =>
  error instanceof NotSent || error instanceof NotSentError
    ? ERRORS.notSent
    : error instanceof Unconfirmed
      ? ERRORS.unconfirmed(reason(error.cause))
      : isGone(error)
        ? ERRORS.gone
        : error instanceof EngineError && error.code !== null
          ? ERRORS.refused(reason(error))
          : ERRORS.uncertain(reason(error));
