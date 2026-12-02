// What a Canvas may do where it is open (.scratch/files-and-documents/issues/18; FIX-SPEC-R6
// S34): name the part the user picked for their next message, and send a reply button's words as
// that message. Beside a chat the session page gives both; on Make's opened piece the piece gives
// both (`PieceCanvas.tsx`); anywhere else (Documents, What Atlas did) the window's default host
// opens the Canvas's own chat with the words in its box, unsent, and offers no Point at a part.
import { createContext, useContext } from "react";
import { type HostMessage, PICKED_MOST, REPLY_MOST } from "../../../canvas/kit/host";
import type { CanvasSelection } from "../../../contract/generated";
import { isRecord } from "../../../shared/narrow";

/** The Canvas a reply came from: its file, and the chat it was asked in (none for a routine's). */
export interface CanvasFrom {
  fileId: string;
  session: string | null;
}

export interface CanvasHost {
  /** Absent where there is no box to name a part for: no Point at a part is offered. */
  pick?: (selection: CanvasSelection) => void;
  reply(text: string, from: CanvasFrom): void;
}

/** The window's host, for a Canvas open anywhere but a chat or Make: a reply opens the Canvas's
 * own chat with its words in the box, unsent (an unsent draft there is kept), and never sends. */
export function defaultCanvasHost({
  unsentIn,
  put,
  openChat,
}: {
  /** The words waiting unsent in a chat's box. */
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

/** What a Canvas's frame said in a message, as its kit says it, or null for anything else. */
export function frameSaid(data: unknown): HostMessage | null {
  const said = isRecord(data) ? data["atlasCanvas"] : undefined;
  if (!isRecord(said)) return null;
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
