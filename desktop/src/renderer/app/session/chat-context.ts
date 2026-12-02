// The chat, the session list and unsent words, owned by the main window so leaving the Session page
// keeps them, and shared with the rail, ⌘K and Home's ask box.
import { createContext, use } from "react";
import type { Chat } from "../../store/chat";
import type { MadeFiles } from "../../store/made-files";
import type { SessionList } from "../../store/sessions";
import type { Unsent } from "../../store/unsent";

export interface ChatStores {
  chat: Chat;
  sessions: SessionList;
  /** What the rep typed in each session's box but hasn't sent. */
  unsent: Unsent;
  /** The files each live answer made without naming them. */
  madeFiles: MadeFiles;
}

/** Deletes a session and its unsent words and files; deleting the one open leaves the user in a
 * fresh one (the session list's `forget`). False when the engine refused. */
export async function deleteSession(
  { sessions, unsent }: ChatStores,
  sessionId: string,
): Promise<boolean> {
  const deleted = await sessions.remove(sessionId);
  if (deleted) unsent.forget(sessionId);
  return deleted;
}

export const ChatContext = createContext<ChatStores | null>(null);

export function useChatStores(): ChatStores {
  const stores = use(ChatContext);
  if (!stores) throw new Error("useChatStores needs the main window's ChatContext");
  return stores;
}
