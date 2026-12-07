// What a waiting task waits on, in the user's words: a wait code never reaches the screen.
import { WAIT_MEANINGS, type WaitMeaning } from "../../contract/generated";

/** Waits that are still Atlas at work, not the user's turn, as the engine's table says. */
export const WORKING_WAITS = new Set(
  Object.entries(WAIT_MEANINGS)
    .filter(([, meaning]) => meaning === "working")
    .map(([wait]) => wait),
);

/** Whether a wait is the user's turn: an approval card's yes, a question's answer or a fix. */
export function needsTheRep(wait: string | null | undefined): boolean {
  const meaning = WAIT_MEANINGS[wait ?? ""];
  return meaning === "approval" || meaning === "question" || meaning === "stuck";
}

/** Whether Continue carries a stopped, failed or waiting task on: a wait for a fix or a hold, never
 * Atlas at work, a question, an approval or a sign-in (Take over's), as the engine's table says. */
export function continues(wait: string | null | undefined): boolean {
  if (!wait) return true;
  const meaning = WAIT_MEANINGS[wait];
  if (!meaning) return true;
  return (meaning === "stuck" || meaning === "held") && wait !== "sign-in";
}

const WORDS: Record<string, string> = {
  "sign-in": "Atlas needs you to sign in",
  budget: "Paused at its spending limit",
  quota: "Paused at an app's usage limit",
  "check-in": "Atlas is checking in",
  reconciliation: "Atlas needs you to check what happened",
  stalled: "Atlas needs you to help it make progress",
  context: "Atlas needs a smaller input to continue",
  iterations: "Atlas reached its step limit",
  "provider-exhausted": "Waiting for the app to recover",
  "plan-limit": "Waiting for your plan's usage limit to reset",
  "routine-pause": "Paused with its routine",
  resolved: "Ready to continue",
  connect: "Atlas needs an app connected again",
  "lost-access": "Waiting for an app to be connected again",
  "try-again": "Atlas couldn't finish this",
  "login-card": "Atlas needs you to sign in",
};

const MEANING_WORDS: Record<WaitMeaning, string> = {
  working: "Working",
  held: "Waiting",
  approval: "Waiting for your yes on a card",
  question: "Atlas has a question",
  stuck: "Paused, waiting on you",
};

/** What a waiting task waits on: its own words, else its meaning's; "Waiting" for a wait the
 * engine's table doesn't name. */
export function waitWords(wait: string | null | undefined): string {
  const meaning = WAIT_MEANINGS[wait ?? ""];
  if (meaning === "working") return MEANING_WORDS.working;
  return (wait && WORDS[wait]) || (meaning ? MEANING_WORDS[meaning] : "Waiting");
}
