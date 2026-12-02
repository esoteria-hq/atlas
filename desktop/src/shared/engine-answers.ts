// How the engine client fails and what it answers besides a result: its errors (an answer the
// engine refused, a request never sent), a request done before whose answer is gone, and the words
// each says to the user.
import { RPC_ERROR_CODES } from "../contract/generated";

// The window's one phrase for Atlas out of reach (R191; shared/reach.ts).
const NOT_CONNECTED = "Atlas can't be reached.";

export class EngineError extends Error {
  /** The JSON-RPC error code, or null when the connection failed before an answer came. */
  readonly code: number | null;
  /** The answered error's `data`, when the engine sent some (V7's 4015 carries its confirm id,
   * question and expiry there); undefined for a connection that failed before an answer came. */
  readonly data: unknown;

  constructor(code: number | null, message: string, data?: unknown) {
    super(message);
    this.name = "EngineError";
    this.code = code;
    this.data = data;
  }
}

/** The engine said it hasn't received a step of an intent (a message under its id). It may
 * still: the step can be on a socket the Client gave up on that the engine still reads
 * (formal/request_keys). So `command` keeps the intent's key, and the intent sent again goes
 * under it, running once whichever arrives first. */
export class NeverReceived extends Error {}

/** A request refused before it was sent, because there was no connection to send it on: unlike an
 * answer lost on the way, the engine never had it. */
export class NotSentError extends EngineError {
  constructor() {
    super(null, NOT_CONNECTED);
    this.name = "NotSentError";
  }
}

/** What `once` and `command` answer when the engine did the request before it restarted (or
 * before Forget everything) and no longer has its answer: it was done, once, and is not done
 * again. Every page reads again (`onLanded`), so what it changed shows; a caller that needs the
 * answer itself says what it does without one, or takes it with `answerOf`. */
export class AlreadyDone {
  readonly kind = "already done";
}
export const ALREADY_DONE = new AlreadyDone();

/** What a caller that needs the answer says when it was done before and its answer is gone. */
export const DONE_BEFORE =
  "Atlas already did this, so it won't do it again. The page shows it now.";
/** What a request whose outcome the engine can't know says: it may have happened. */
export const UNSURE =
  "Atlas stopped before it could say whether this went through. Check before asking again.";

/** What a command says when one of its steps was done before a restart and its answer is gone:
 * the command can't go on without it, and its key goes, so pressing again starts it afresh. */
export const STEP_ANSWER_GONE =
  "Atlas lost track of this when it restarted, so it stopped. Try again.";

/** What a failed request says to the user: the Client's own words when Atlas did it before
 * (`DONE_BEFORE`) or can't say whether it went through (`UNSURE`), which a page's own failure
 * words never hide; the engine's refusal in its words when `refusals` (a full list, a rule
 * gone); else `otherwise`. */
export function failureWords(
  error: unknown,
  otherwise: string,
  { refusals = false }: { refusals?: boolean } = {},
): string {
  if (!(error instanceof EngineError)) return otherwise;
  const known: readonly (number | null)[] = [
    RPC_ERROR_CODES.ALREADY_ANSWERED,
    RPC_ERROR_CODES.OUTCOME_UNKNOWN,
    ...(refusals ? [RPC_ERROR_CODES.INVALID_PARAMS] : []),
  ];
  return known.includes(error.code) ? error.message : otherwise;
}

/** The answer itself; done before, with its answer gone, it rejects saying so (`DONE_BEFORE`). */
export function answerOf<T>(answer: T | AlreadyDone): T {
  if (answer instanceof AlreadyDone)
    throw new EngineError(RPC_ERROR_CODES.ALREADY_ANSWERED, DONE_BEFORE);
  return answer;
}

/** Why a request failed, in words for the user: the engine's message, or the error's own. */
export const reason = (error: unknown): string =>
  error instanceof Error ? error.message : String(error);
