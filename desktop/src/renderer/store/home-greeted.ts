// Whether Home has greeted the user on this computer: a per-viewer convenience, kept in
// localStorage. The one owner of its key (stored-values.json).
import { useState } from "react";
import { keep, readKept } from "./kept";

const GREETED = "atlas.home.greeted";

/** Whether Home greeted the user here before this window opened, read once. Without storage
 * every visit is greeted as a return, never welcomed again and again. */
export function useGreetedHere(): boolean {
  const [greeted] = useState(() => readKept(GREETED, "1") !== null);
  return greeted;
}

/** Home has greeted the user here. */
export function rememberGreeted(): void {
  keep(GREETED, "1");
}

/** The greeting's draw for this part of the day (R124, D8): chosen when the part begins, or at
 * the first Home of the session, and kept for this window until the part of the day (or the
 * weekday) changes, so two visits a minute apart read the same. `moment` names the part:
 * "evening 2" is Tuesday's evening. */
let drawn: { moment: string; draw: number } | null = null;

export function greetingDraw(moment: string, choose: () => number = Math.random): number {
  if (drawn?.moment !== moment) drawn = { moment, draw: choose() };
  return drawn.draw;
}

/** For tests: forget the kept draw. */
export function forgetGreetingDraw(): void {
  drawn = null;
}
