// What the user has just handed Atlas about someone, so the key pressed says it is under way,
// here and on their page, until what comes of it is there or it has plainly not come.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { after } from "../lib/timers";

const $asked = atom<ReadonlySet<string>>(new Set());
/** A draft is there well before this; past it the key is offered again. */
const LONGEST_MS = 180_000;
const keyOf = (path: string, what: string) => `${path}\n${what}`;

export function markAsked(path: string, what: string): void {
  const key = keyOf(path, what);
  $asked.set(new Set([...$asked.get(), key]));
  after(LONGEST_MS, () => $asked.set(new Set([...$asked.get()].filter((one) => one !== key))));
}

export function useAsked(): (path: string, what: string) => boolean {
  const asked = useStore($asked);
  return (path, what) => asked.has(keyOf(path, what));
}

/** Forgets all of it: another sign-in's people, or the next test's. */
export const forgetAsked = (): void => $asked.set(new Set());
