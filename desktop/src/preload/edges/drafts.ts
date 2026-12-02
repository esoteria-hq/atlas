// window.atlas.drafts: the words and attachments typed but not sent, read once for the first
// paint and saved as typed. Main answers in main/draft-runtime.ts (`startDrafts`).
import type { DraftBridge, DraftFile, DraftSnapshot } from "../drafts";
import { custom, edge, invoke, sync } from "../edge";
import { isRecord } from "../../shared/narrow";

declare module "../bridge" {
  interface AtlasBridge {
    drafts: DraftBridge;
  }
}

const read = sync<ReturnType<DraftBridge["read"]>>("atlas:drafts-read");

const DRAFTS_UNREAD = "Saved drafts could not be read.";

/** The drafts main read, none when main had no answer; any of it in another shape is none read,
 * with why. */
function draftsFrom(said: unknown): ReturnType<DraftBridge["read"]> {
  if (said === undefined) return { drafts: {}, error: null };
  const unread = { drafts: {}, error: DRAFTS_UNREAD };
  if (!isRecord(said) || !isRecord(said["drafts"])) return unread;
  const error = said["error"];
  if (error !== null && typeof error !== "string") return unread;
  const drafts: DraftSnapshot = {};
  for (const [key, draft] of Object.entries(said["drafts"])) {
    if (!isRecord(draft) || typeof draft["text"] !== "string") return unread;
    const files = draft["files"];
    if (!Array.isArray(files)) return unread;
    const kept = files.map(draftFileOf);
    if (!kept.every((file) => file !== null)) return unread;
    drafts[key] = { text: draft["text"], files: kept };
  }
  return { drafts, error };
}

function draftFileOf(file: unknown): DraftFile | null {
  if (!isRecord(file)) return null;
  const { name, type, modified, bytes } = file;
  if (typeof name !== "string" || typeof type !== "string" || typeof modified !== "number")
    return null;
  return bytes instanceof Uint8Array ? { name, type, modified, bytes } : null;
}

export const draftsEdge = edge(
  "drafts",
  {
    read: custom((pipe) => () => draftsFrom(pipe.sendSync(read))),
    setText: invoke("atlas:drafts-text", 2),
    setFiles: invoke("atlas:drafts-files", 2),
  },
  { read },
);
