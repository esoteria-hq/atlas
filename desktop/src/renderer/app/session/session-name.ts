// What a chat is called: its title, or "New chat" until the model or the user names it, never its
// first message (.scratch/verification-2026-11-03/issues/77-new-chat-until-named.md).
import { useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";

/** An unnamed chat's name wherever one shows: the rail, ⌘K, the window title, Needs you. */
export const NEW_CHAT = "New chat";

export function sessionName(entry: Pick<SessionListEntry, "title">): string {
  return entry.title || NEW_CHAT;
}

/** Whether the chat's name landed while this has been showing it, which then fades in: it was
 * unnamed when first shown and is named now. */
export function useNameLanded(title: string): boolean {
  const [unnamedAtFirst] = useState(title === "");
  return unnamedAtFirst && title !== "";
}

/** The classes a name that just landed fades in with, held still when less motion is asked for. */
export const NAME_LANDED = "animate-name-in motion-reduce:animate-none";
