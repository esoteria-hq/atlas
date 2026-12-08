// Whether Home has greeted the user on this computer; the one owner of its stored key.
import { useState } from "react";
import { holdKept, keep, readKept } from "./kept";

const GREETED = "atlas.home.greeted";

/** Whether Home greeted the user here before this window opened, read once. Without storage
 * every visit is greeted as a return, never welcomed again and again. */
export function useGreetedHere(): boolean {
  const [greeted] = useState(() => readKept(GREETED, "1") !== null);
  return greeted;
}

export function rememberGreeted(): void {
  keep(GREETED, "1");
}

/** Holds what this owner keeps across Sign out's emptying of the storage (store/sign-out.ts). */
export const holdGreeted = () => holdKept([GREETED]);

let drawn: { moment: string; draw: number } | null = null;

export function greetingDraw(moment: string, choose: () => number = Math.random): number {
  if (drawn?.moment !== moment) drawn = { moment, draw: choose() };
  return drawn.draw;
}

export function forgetGreetingDraw(): void {
  drawn = null;
}
