// The fields a Compose press reads off the engine's `message.complete`.
import type { MessageCompletePayload } from "../../contract/generated";
import { type AnswerVisual, answerVisualOf } from "../../shared/answer-visual";

/** Whether the answer is text to put somewhere (true) or an answer to read (false); null when the
 * answer didn't say. */
export const toTypeOf = (done: MessageCompletePayload): boolean | null => done.to_type ?? null;

/** The answer's small visual, held to its bounds; null without one. */
export const visualOf = (done: MessageCompletePayload): AnswerVisual | null =>
  answerVisualOf(Reflect.get(done, "visual"));

/** The full answer is more than fits the capsule. */
export const biggerOf = (done: MessageCompletePayload): boolean =>
  Reflect.get(done, "bigger") === true;

/** The engine can open this press's session in Atlas's window at its answer: the sheet then has
 * the door. */
export const openableOf = (done: MessageCompletePayload): boolean =>
  Reflect.get(done, "openable") === true;
