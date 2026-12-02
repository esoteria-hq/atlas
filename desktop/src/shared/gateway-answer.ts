// Reading the gateway's account answers, for the desktop's main process and the website alike.
import { type InviteView, isInviteView } from "../contract/generated";
import type { Guard } from "../contract/guards";
import { isRecord } from "./narrow";

/** A whole answer as the gateway sends it, checked by its contract's guard (generated.ts,
 * `isAccountView`…); a body that isn't JSON, or isn't in the contract's shape, rejects. */
export async function contractAnswer<T>(answer: Response, isAnswer: Guard<T>): Promise<T> {
  const body: unknown = await answer.json();
  if (!isAnswer(body)) throw new Error("The server's answer isn't one this Atlas can read.");
  return body;
}

/** An answer's fields, or none when there is no answer or it isn't an object of fields. */
export async function answerOf(answer: Response | null): Promise<Record<string, unknown>> {
  const body: unknown = await answer?.json().catch(() => null);
  return isRecord(body) ? body : {};
}

/** The invite read's answer: null for a server without invites (404); any other failure throws,
 * the server's status in its message for the log, never the user's words. */
export async function inviteOf(answer: Response): Promise<InviteView | null> {
  if (answer.status === 404) return null;
  if (!answer.ok) throw new Error(`The invite read failed with ${answer.status}.`);
  return contractAnswer(answer, isInviteView);
}

/** What the user reads when asking for their invite's phone page by email didn't reach the
 * gateway and it gave no words of its own. */
export const COULDNT_EMAIL_INVITE = "Atlas couldn't ask for the email. Try again.";

/** The gateway's words for why it refused, when it gave any. */
export function refusalOf(body: Record<string, unknown>): string | undefined {
  return typeof body["error"] === "string" ? body["error"] : undefined;
}
