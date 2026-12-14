// What a Canvas may do where it is open: name the part the user picked, and send a reply's words.
import { createContext, useContext } from "react";
import { type HostMessage, PICKED_MOST, REPLY_MOST } from "../../../canvas/kit/host";
import type { CanvasSelection, ReviewComment } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";

export interface CanvasFrom {
  fileId: string;
  session: string | null;
}

export interface CanvasHost {
  pick?: (selection: CanvasSelection) => void;
  reply(text: string, from: CanvasFrom): void;
  applyComments?: (summary: string, comments: ReviewComment[]) => boolean;
}

/** The host outside a chat or Make: a reply opens the Canvas's chat with its words, unsent. */
export function defaultCanvasHost({
  unsentIn,
  put,
  openChat,
}: {
  unsentIn: (session: string) => string;
  put: (session: string, text: string) => void;
  openChat: (session: string) => void;
}): CanvasHost {
  return {
    reply(text, { session }) {
      if (!session) return;
      if (!unsentIn(session).trim()) put(session, text);
      openChat(session);
    },
  };
}

export const CanvasHostContext = createContext<CanvasHost | null>(null);

export const useCanvasHost = (): CanvasHost | null => useContext(CanvasHostContext);

const ALLOWED_LINK_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

function validExternalLink(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  try {
    const parsed = new URL(raw);
    return ALLOWED_LINK_PROTOCOLS.has(parsed.protocol) ? parsed.href : null;
  } catch {
    return null;
  }
}

export function frameSaid(data: unknown): HostMessage | null {
  const said = isRecord(data) ? data["atlasCanvas"] : undefined;
  if (!isRecord(said)) return null;
  if (said["kind"] === "open_link") {
    const url = validExternalLink(said["url"]);
    return url ? { kind: "open_link", url } : null;
  }
  const text = typeof said["text"] === "string" ? said["text"] : "";
  if (said["kind"] === "reply" && text.trim())
    return { kind: "reply", text: text.slice(0, REPLY_MOST) };
  const { at, block, row } = said;
  if (said["kind"] !== "selection" || typeof at !== "string" || !/^\d+:\d+$/.test(at)) return null;
  return {
    kind: "selection",
    at,
    block: typeof block === "string" && block ? block.slice(0, 60) : "Block",
    row: typeof row === "number" && Number.isInteger(row) && row >= 0 ? row : null,
    text: text.slice(0, PICKED_MOST),
  };
}
