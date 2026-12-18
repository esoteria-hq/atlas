// Composer input ergonomics preference: Send with ⌘↵ / Ctrl+↵ (Enter inserts a newline).
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { holdKept, keep, readKept } from "./kept";

const SEND_MOD_ENTER_KEY = "atlas.composer.sendWithModEnter";

/** Keeps the user's send-key preference across Sign out's storage reset. */
export const holdComposerPrefs = () => holdKept([SEND_MOD_ENTER_KEY]);

function readStored(): boolean {
  return readKept(SEND_MOD_ENTER_KEY) === "1";
}

export const $sendWithModEnter = atom<boolean>(readStored());

export function setSendWithModEnter(enabled: boolean): void {
  $sendWithModEnter.set(enabled);
  keep(SEND_MOD_ENTER_KEY, enabled ? "1" : null);
}

export function useSendWithModEnter(): boolean {
  return useStore($sendWithModEnter);
}
