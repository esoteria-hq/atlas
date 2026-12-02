// A file the rep sent with a message, read back from the engine (`message_file.read`) a chunk at a
// time, to show a picture they sent in the chat.
import type { EngineClient } from "../../shared/engine-client";

export async function readMessageFile(
  engine: EngineClient,
  sessionId: string,
  fileId: string,
): Promise<Uint8Array> {
  const chunks: Uint8Array[] = [];
  let offset = 0;
  let digest: string | null = null;
  for (;;) {
    const chunk = await engine.request("message_file.read", {
      session_id: sessionId,
      file_id: fileId,
      offset,
    });
    if (digest !== null && chunk.digest !== digest) throw new Error("The file changed.");
    digest = chunk.digest;
    const data = Uint8Array.from(atob(chunk.data), (c) => c.charCodeAt(0));
    chunks.push(data);
    offset = chunk.next_offset;
    if (chunk.eof || data.length === 0) break;
  }
  const whole = new Uint8Array(offset);
  let at = 0;
  for (const piece of chunks) {
    whole.set(piece, at);
    at += piece.length;
  }
  return whole;
}
