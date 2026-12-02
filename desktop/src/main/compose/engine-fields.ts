// Engine fields a Compose press reads before the contract has them (FIX-SPEC-QUEUE ground rule:
// one seam each, drawn only when present). When the engine ships a field and the contract is
// regenerated, this file is the one to change.
import type { MessageCompletePayload } from "../../contract/generated";
import { type AnswerVisual, answerVisualOf } from "../../shared/answer-visual";

/** Whether the answer is text to put somewhere (true) or an answer to read (false), engine ask
 * 44's `to_type` on `message.complete`; null when the answer didn't say. */
export const toTypeOf = (done: MessageCompletePayload): boolean | null => done.to_type ?? null;

/** The answer's small visual (engine ask 43), held to its bounds; null without one. */
export const visualOf = (done: MessageCompletePayload): AnswerVisual | null =>
  answerVisualOf(Reflect.get(done, "visual"));

/** The full answer is more than fits the capsule (engine ask 43's `bigger`). */
export const biggerOf = (done: MessageCompletePayload): boolean =>
  Reflect.get(done, "bigger") === true;

/** The engine can open this press's session in Atlas's window at its answer (pill ask 3,
 * ESO-106): the sheet then has the door (P47). */
export const openableOf = (done: MessageCompletePayload): boolean =>
  Reflect.get(done, "openable") === true;
