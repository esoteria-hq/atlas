// Starting a piece (FIX-SPEC-R6 S11; REDESIGN-R6 5.3): a piece is a chat. The ask goes to Atlas in
// a chat of its own without leaving the page, as `askInBackground` does, with the kind and ratio
// written into its first words and the reference pictures sent first, as the composer sends them.
// Unlike `askInBackground` it says nothing in a toast: the making tile is the answer. The make is
// recorded at once (`made-here`), so its tile leads the grid the moment it starts.
import type { QueryClient } from "@tanstack/react-query";
import type { CanvasSelection } from "../../../contract/generated";
import { type EngineClient, reason } from "../../api";
import { sendFiles } from "../../store/chat-files";
import { submitOnce } from "../../store/sent-once";
import { askOf, type MakeKind, type Ratio } from "./kinds";
import { markFailed, placeSession, recordMade } from "./made-here";

/** The same make pressed again this soon is the same press. */
const ASKED_AGAIN_MS = 5_000;

export interface PieceTo {
  engine: EngineClient;
  queries: QueryClient;
  /** The rail's chats, read again once the chat exists. */
  refreshChats: () => void;
}

export interface PieceAsk {
  kind: MakeKind;
  ratio: Ratio;
  words: string;
  files: readonly File[];
}

/** Starts the piece and returns its record's id; null, and nothing sent, while Atlas can't be
 * reached or with no words. The chat's id arrives on the record when the engine makes it. */
export function startPiece(to: PieceTo, ask: PieceAsk): string | null {
  const { engine, queries } = to;
  const words = ask.words.trim();
  if (!words || engine.state !== "open") return null;
  const text = askOf(ask.kind, words, ask.ratio);
  const id = crypto.randomUUID();
  recordMade(queries, {
    id,
    session: null,
    kind: ask.kind.id,
    ratio: ask.ratio,
    words,
    files: ask.files.map((file) => file.name),
    startedAt: Date.now(),
  });
  const files = [...ask.files];
  engine
    .command(
      "make a piece",
      { text, id },
      async (key) => {
        const { session_id } = await engine.once("session.create", {}, { under: key });
        placeSession(queries, id, session_id);
        const sent = files.length ? await sendFiles(engine, session_id, files) : [];
        const fileIds = sent.flatMap((file) => (file.id ? [file.id] : []));
        await submitOnce(
          engine,
          { session_id, text, ...(fileIds.length ? { file_ids: fileIds } : {}) },
          { current: () => true, id: key.value },
        );
      },
      { repeatMs: ASKED_AGAIN_MS },
    )
    .then(to.refreshChats, (error: unknown) => markFailed(queries, id, reason(error)));
  return id;
}

/** Words for a piece's own chat, sent there in the background without leaving the page (S13): a
 * change asked of an open piece. False, and nothing sent, while Atlas can't be reached. */
export function sendToPiece(
  to: Pick<PieceTo, "engine">,
  session: string,
  text: string,
  onFailed: (why: string) => void,
  /** The part of the piece's Canvas the user pointed at, sent with the words (S34). */
  selection: CanvasSelection | null = null,
): boolean {
  const { engine } = to;
  if (!text.trim() || engine.state !== "open") return false;
  engine
    .command(
      "change a piece",
      { session, text },
      async (key) => {
        // The engine takes a message only in a chat open on this connection.
        await engine.request("session.resume", { session_id: session });
        await submitOnce(
          engine,
          { session_id: session, text, ...(selection && { canvas_selection: selection }) },
          { current: () => true, id: key.value },
        );
      },
      { repeatMs: ASKED_AGAIN_MS },
    )
    .catch((error: unknown) => onFailed(reason(error)));
  return true;
}
