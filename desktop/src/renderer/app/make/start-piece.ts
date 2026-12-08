// Starting a piece: the ask goes to Atlas in a chat of its own without leaving the page.
import type { QueryClient } from "@tanstack/react-query";
import type { CanvasSelection } from "../../../contract/generated";
import type { RequestKey } from "../../../shared/request-keys";
import { ASKED_AGAIN_MS, type EngineClient, reason } from "../../api";
import { sendFiles } from "../../store/chat-files";
import { submitOnce } from "../../store/sent-once";
import { askOf, type MakeKind, type Ratio } from "./kinds";
import { madeHereQuery, markFailed, placeSession, recordOrResume, replaceMade } from "./made-here";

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
  /** The make whose Try again brought these words back, so they make anew. */
  after?: string;
}

/** The makings this window started, by request key: the same make pressed again shares its
 * making and sends nothing; one that failed is let go, so pressing again carries it on. */
const makings = new Map<string, Promise<void>>();

/**
 * Starts the piece; false, and nothing sent, offline or with no words. The make's record goes by
 * its request key, so the same make pressed again in its hold starts nothing more.
 */
export function startPiece(to: PieceTo, ask: PieceAsk): boolean {
  const words = ask.words.trim();
  if (!words || to.engine.state !== "open") return false;
  const text = askOf(ask.kind, words, ask.ratio);
  const files = ask.files.map((file) => [file.name, file.size, file.lastModified]);
  to.engine
    .command(
      "make a piece",
      { text, files, after: ask.after },
      (key) => makingUnder(key.value, () => make(to, key, { ...ask, words, text })),
      { repeatMs: ASKED_AGAIN_MS },
    )
    .then(to.refreshChats, () => undefined);
  return true;
}

function makingUnder(id: string, start: () => Promise<void>): Promise<void> {
  const going = makings.get(id);
  if (going) return going;
  const making = start();
  makings.set(id, making);
  making.catch(() => makings.delete(id));
  return making;
}

/** Records the make under its key and sends it; only this, the press that owns the making, marks
 * its tile failed. */
async function make(
  { engine, queries }: PieceTo,
  key: RequestKey,
  ask: PieceAsk & { text: string },
): Promise<void> {
  const id = key.value;
  const previous = queries
    .getQueryData(madeHereQuery().queryKey)
    ?.find((one) => one.id === ask.after);
  const made = {
    id,
    session: null,
    kind: ask.kind.id,
    ratio: ask.ratio,
    words: ask.words,
    files: ask.files.map((file) => file.name),
    startedAt: Date.now(),
  };
  if (!previous) recordOrResume(queries, made);
  try {
    const { session_id } = await engine.once("session.create", {}, { under: key });
    if (!previous) placeSession(queries, id, session_id);
    const sent = ask.files.length ? await sendFiles(engine, session_id, ask.files) : [];
    const fileIds = sent.flatMap((file) => (file.id ? [file.id] : []));
    await submitOnce(
      engine,
      { session_id, text: ask.text, ...(fileIds.length ? { file_ids: fileIds } : {}) },
      { current: () => true, id },
    );
    if (previous) replaceMade(queries, previous.id, { ...made, session: session_id });
  } catch (error) {
    if (!previous) markFailed(queries, id, reason(error));
    throw error;
  }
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
