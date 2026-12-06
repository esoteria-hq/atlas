// Starting a piece: the ask goes to Atlas in a chat of its own without leaving the page.
import type { QueryClient } from "@tanstack/react-query";
import type { CanvasSelection } from "../../../contract/generated";
import { type EngineClient, reason } from "../../api";
import { sendFiles } from "../../store/chat-files";
import { submitOnce } from "../../store/sent-once";
import { askOf, type MakeKind, type Ratio } from "./kinds";
import { markFailed, placeSession, recordMade } from "./made-here";

const ASKED_AGAIN_MS = 5_000;

export interface PieceTo {
  engine: EngineClient;
  queries: QueryClient;
  refreshChats: () => void;
}

export interface PieceAsk {
  kind: MakeKind;
  ratio: Ratio;
  words: string;
  files: readonly File[];
}

/**
 * Starts the piece and returns its record's id; null, and nothing sent, offline or with no words.
 */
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

/** Sends a change to an open piece's chat in the background; false, and nothing sent, offline. */
export function sendToPiece(
  to: Pick<PieceTo, "engine">,
  session: string,
  text: string,
  onFailed: (why: string) => void,
  selection: CanvasSelection | null = null,
): boolean {
  const { engine } = to;
  if (!text.trim() || engine.state !== "open") return false;
  engine
    .command(
      "change a piece",
      { session, text },
      async (key) => {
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
