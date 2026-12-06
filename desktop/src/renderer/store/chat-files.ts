// The files on the user's message, sent to the engine in chunks before its words.
import { answerOf } from "../api";
import type { MessageFileView } from "../../contract/generated";
import { type EngineClient, EngineError } from "../api";
import { mostBytesOf } from "../app/session/extras-words";
import { sleep } from "../lib/timers";

/** A file on one of the user's messages: its id once the engine keeps it. */
export interface MessageFile {
  id: string | null;
  name: string;
  size: number;
  mediaType: string;
}

/** A message's files as the engine kept them, and the session they went to. */
export interface SentFiles {
  sessionId: string;
  files: MessageFile[];
}

const CHUNK_BYTES = 1024 * 1024;
const RESUME_TRIES = 30;
const RESUME_WAIT_MS = 2_000;

export const messageFile = (file: MessageFileView): MessageFile => ({
  id: file.id,
  name: file.name,
  size: file.size,
  mediaType: file.media_type,
});

/** Send each file whole, one after another; rejects with the engine's refusal of any of them. */
export async function sendFiles(
  engine: EngineClient,
  sessionId: string,
  files: readonly File[],
  owner?: { task_id: string; question_id: string },
): Promise<MessageFile[]> {
  const sent: MessageFile[] = [];
  for (const file of files) sent.push(await sendFile(engine, sessionId, file, owner));
  return sent;
}

async function sendFile(
  engine: EngineClient,
  sessionId: string,
  file: File,
  owner?: { task_id: string; question_id: string },
): Promise<MessageFile> {
  const most = mostBytesOf(file);
  if (file.size > most) throw new Error(`${file.name} is over ${most / (1024 * 1024)} MB.`);
  // WebCrypto's SHA-256 takes the whole file, so it is held whole once; each chunk is a view of it.
  const bytes = new Uint8Array(await file.arrayBuffer());
  const { file_id } = await engine
    .once("message_file.start", {
      session_id: sessionId,
      ...owner,
      name: file.name,
      media_type: file.type,
      size: bytes.length,
    })
    .then(answerOf);
  for (let offset = 0; offset < bytes.length;)
    offset = await sendChunk(engine, file_id, bytes, offset);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const sha256 = Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return messageFile(
    (await engine.once("message_file.finish", { file_id, sha256 }).then(answerOf)).file,
  );
}

async function sendChunk(
  engine: EngineClient,
  file_id: string,
  bytes: Uint8Array,
  offset: number,
): Promise<number> {
  for (let tries = 1; ; tries += 1) {
    try {
      const data = base64(bytes.subarray(offset, offset + CHUNK_BYTES));
      return (await engine.once("message_file.write", { file_id, offset, data }).then(answerOf))
        .received;
    } catch (error) {
      if (!(error instanceof EngineError) || error.code !== null || tries >= RESUME_TRIES)
        throw error;
      await sleep(RESUME_WAIT_MS);
      offset = await arrived(engine, file_id, offset);
    }
  }
}

async function arrived(engine: EngineClient, file_id: string, offset: number): Promise<number> {
  try {
    return (await engine.request("message_file.received", { file_id })).received;
  } catch (error) {
    if (error instanceof EngineError && error.code === null) return offset;
    throw error;
  }
}

function base64(bytes: Uint8Array): string {
  let binary = "";
  for (let at = 0; at < bytes.length; at += 0x8000)
    binary += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(binary);
}
