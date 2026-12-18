// Pinned chats in the sidebar, kept on this computer by session id.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { keep, readKept } from "./kept";

const KEY = "atlas.sessions.pinned";

const read = (): readonly string[] => {
  try {
    const parsed: unknown = JSON.parse(readKept(KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter((each) => typeof each === "string") : [];
  } catch {
    return [];
  }
};

export const $pinnedChats = atom<readonly string[]>(read());

export function togglePinnedChat(sessionId: string): void {
  const current = $pinnedChats.get();
  const next = current.includes(sessionId)
    ? current.filter((each) => each !== sessionId)
    : [sessionId, ...current];
  $pinnedChats.set(next);
  keep(KEY, next.length > 0 ? JSON.stringify(next) : null);
}

export function setPinnedChats(sessionIds: readonly string[]): void {
  const next = [...new Set(sessionIds)];
  $pinnedChats.set(next);
  keep(KEY, next.length > 0 ? JSON.stringify(next) : null);
}

export function clearPinnedChats(): void {
  $pinnedChats.set([]);
  keep(KEY, null);
}

export function usePinnedChats(): readonly string[] {
  return useStore($pinnedChats);
}
