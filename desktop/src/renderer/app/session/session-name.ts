// What a chat is called: its title, or "New chat" until the model or the user names it.
import { useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";

export const NEW_CHAT = "New chat";

export function sessionName(entry: Pick<SessionListEntry, "title">): string {
  return entry.title || NEW_CHAT;
}

/** True once a chat unnamed when first shown has been named; the name then fades in. */
export function useNameLanded(title: string): boolean {
  const [unnamedAtFirst] = useState(title === "");
  return unnamedAtFirst && title !== "";
}

export const NAME_LANDED = "animate-name-in motion-reduce:animate-none";
