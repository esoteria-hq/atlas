// A file the user sent with a message, opened in the side pane like a file Atlas made (id `sent:`).
import type { EngineClient } from "../../shared/engine-client";
import { type EngineRoutes, withEngineFiles } from "./engine-reads";
import { readMessageFile } from "./message-file-bytes";
import type { AtlasSources } from "./sources";

const PREFIX = "sent:";

interface SentFile {
  sessionId: string;
  fileId: string;
  size: number;
  name: string;
}

/** The pane's id for a file the user sent. */
export const sentFileId = ({ sessionId, fileId, size, name }: SentFile): string =>
  `${PREFIX}${sessionId}:${fileId}:${size}:${encodeURIComponent(name)}`;

/** A sent file's pane id read back; null for any other file. */
export function sentFileOf(id: string): SentFile | null {
  if (!id.startsWith(PREFIX)) return null;
  const [sessionId, fileId, size, name] = id.slice(PREFIX.length).split(":");
  if (!sessionId || !fileId || !size || name === undefined) return null;
  return { sessionId, fileId, size: Number(size), name: decodeURIComponent(name) };
}

/** `sources` with every `sent:` id read back from the engine. */
export function withSentFiles<S extends EngineRoutes>(
  engine: EngineClient,
  sources: S,
): S & Pick<AtlasSources, "filePicture"> {
  const named = (sent: SentFile) => ({ session_id: sent.sessionId, file_id: sent.fileId });
  return withEngineFiles(
    {
      of: sentFileOf,
      size: (sent) => sent.size,
      bytes: (sent) => readMessageFile(engine, sent.sessionId, sent.fileId),
      text: (sent) => engine.request("message_file.text", named(sent)),
      sheets: (sent) => engine.request("message_file.sheets", named(sent)),
      picture: (sent) => engine.request("message_file.picture", named(sent)),
    },
    sources,
  );
}
