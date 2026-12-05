// The chat, session list and unsent words, held by the main window so leaving a chat keeps them.
import { createContext, use } from "react";
import type { Chat } from "../../store/chat";
import type { MadeFiles } from "../../store/made-files";
import type { SessionList } from "../../store/sessions";
import type { Unsent } from "../../store/unsent";

export interface ChatStores {
  chat: Chat;
  sessions: SessionList;
  /** What the user typed in each session's box but hasn't sent. */
  unsent: Unsent;
  /** The files each live answer made without naming them. */
  madeFiles: MadeFiles;
}

/** Deleting the open session leaves the user in a fresh one. False when the engine refused. */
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
