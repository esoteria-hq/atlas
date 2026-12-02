// Approving a card that spends with this computer's passkey (Grok's spend approval,
// .scratch/approvals-auto-review/issues/11-purchases-need-a-passkey.md): the engine refuses its
// Approve without one (NEEDS_A_PASSKEY), so a challenge from passkey.begin is signed here after
// Touch ID and the decision goes again with the signature. The engine checks it; nothing here
// decides that a card may pay. With no passkey on this computer yet, the card offers to add one.
import { RPC_ERROR_CODES, type PasskeyAssertion } from "../../contract/generated";
import type { AtlasBridge, PasskeyFailure } from "../../preload/bridge";
import { type EngineClient, EngineError, reason } from "../api";
import type { CardEdits } from "./chat-cards";

/** What the ceremony needs of this computer: its passkey (absent at the website) and its id on
 * the device line. */
export interface PasskeyPorts {
  passkey: AtlasBridge["passkey"];
  thisDevice(): Promise<string>;
}

/** How asking for the passkey ended: signed, this computer has none yet, or nothing was paid
 * and why. */
export type Signing =
  | { kind: "signed"; passkey: PasskeyAssertion }
  | { kind: "none_yet" }
  | { kind: "not_paid"; problem: string };

export const NONE_YET = "No passkeys yet. Add one to approve purchases from this computer.";

const NOT_PAID: Record<PasskeyFailure, string> = {
  cancelled: "Touch ID was cancelled, so nothing was paid.",
  unavailable:
    "This computer can't hold a passkey yet, so purchases can't be approved here. Approve it in" +
    " Atlas on a Mac with Touch ID.",
  no_passkey: "This computer's passkey is gone, so nothing was paid.",
  failed: "Your passkey couldn't sign this purchase, so nothing was paid. Approve it again.",
};
const NOT_HERE = "Approve purchases in the Atlas app on your computer: nothing was paid.";
const NOT_MADE = "This computer couldn't make a passkey, so nothing was paid.";

/** The ports window.atlas gives, read when asked. */
export const windowPasskeys = (): PasskeyPorts => ({
  passkey: window.atlas.passkey,
  thisDevice: () => window.atlas.thisDevice(),
});

/** Whether the engine refused a yes for want of the passkey's signature. */
export const needsPasskey = (error: unknown): error is EngineError =>
  error instanceof EngineError && error.code === RPC_ERROR_CODES.NEEDS_A_PASSKEY;

/** This computer's passkey's signature for the card's yes as `edits` make it, after Touch ID. */
export async function passkeySigned(
  engine: EngineClient,
  ports: PasskeyPorts,
  ask: { approvalId: string; revision: number; edits: CardEdits | undefined },
): Promise<Signing> {
  const { passkey } = ports;
  if (!passkey) return { kind: "not_paid", problem: NOT_HERE };
  try {
    const begun = await engine.request("passkey.begin", {
      approval_id: ask.approvalId,
      expected_revision: ask.revision,
      device_id: await ports.thisDevice(),
      ...(ask.edits && Object.keys(ask.edits).length ? { edits: ask.edits } : {}),
    });
    if (!begun.registered || !begun.challenge || !begun.challenge_id) return { kind: "none_yet" };
    const signed = await passkey.sign(begun.challenge);
    if (!signed.ok) return { kind: "not_paid", problem: NOT_PAID[signed.why] };
    return {
      kind: "signed",
      passkey: { challenge_id: begun.challenge_id, signature: signed.signature },
    };
  } catch (error) {
    return { kind: "not_paid", problem: reason(error) };
  }
}

/** Makes this computer's passkey and registers it with the engine: null once it is, else why
 * not in the user's words. Never rejects. */
export async function addPasskey(
  engine: EngineClient,
  ports: PasskeyPorts,
): Promise<string | null> {
  const { passkey } = ports;
  if (!passkey) return NOT_HERE;
  const made = await passkey.create().catch(() => null);
  if (!made) return NOT_MADE;
  if (!made.ok) return NOT_PAID[made.why];
  try {
    await engine.once("passkey.register", {
      device_id: await ports.thisDevice(),
      public_key: made.publicKey,
      algorithm: made.algorithm,
    });
  } catch (error) {
    return reason(error);
  }
  return null;
}
