// A Compose press that drafted cards, for the drafted-card tests: the press, a word said over
// its card, and the card the capsule shows.
import { vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { composeHarness, draftedCard } from "./compose-harness";

export const settle = () => vi.advanceTimersByTimeAsync(0);
export type Harness = ReturnType<typeof composeHarness>;

/** The user holds the Compose key while the capsule shows the card and says `words`. */
export async function say(compose: Harness, words: string): Promise<void> {
  compose.voice.final = async () => words;
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
}

/** A press whose run drafted these cards (an invite by default), heard `meanwhile` while it
 * still worked, then ended. */
export async function drafted(
  cards = [draftedCard()],
  meanwhile: (engine: Harness["engine"]) => void = () => undefined,
): Promise<Harness> {
  const compose = composeHarness();
  compose.voice.final = async () => "invite Priya for Thursday at 3";
  compose.controller.handle({ kind: "prepare" });
  await settle();
  compose.controller.handle({ kind: "begin", latched: false });
  compose.controller.handle({ kind: "finish" });
  await settle();
  for (const card of cards) compose.engine.send("approval.request", { card });
  meanwhile(compose.engine);
  compose.engine.answer("It's waiting for your approval.");
  return compose;
}

export const shownCard = (compose: Harness) =>
  (compose.capsule.view as Extract<CapsuleView, { kind: "answer" }> | undefined)?.card;
