// This computer's passkey in the renderer tests, both sides of it: the fake engine's passkey.*
// methods (each computer registers once; a challenge names its card and is good once) and its
// check on an Approve of a card with a charge, and the fake window.atlas.passkey that makes a
// passkey and signs a challenge as Touch ID would, or as the user cancelling it does.
import {
  RPC_ERROR_CODES,
  type ApprovalCard,
  type PasskeyAssertion,
  type RpcFailure,
} from "../../src/contract/generated";
import type { AtlasBridge, PasskeyFailure } from "../../src/preload/bridge";
import type { FakeEngine } from "./fake-engine";

/** The signature the fake bridge makes over a challenge, which the fake engine checks. */
const signatureOver = (challenge: string) => `signed:${challenge}`;

export class FakePasskeys {
  /** Each computer's registered public key, by its device id. */
  readonly registered = new Map<string, string>();
  private readonly challenges = new Map<string, { cardId: string; challenge: string }>();
  private issued = 0;

  constructor(private readonly cards: Map<string, ApprovalCard>) {}

  readonly handlers: Pick<FakeEngine["handlers"], "passkey.begin" | "passkey.register"> = {
    "passkey.begin": ({ approval_id, device_id }, { answer, refuse }) => {
      const card = this.cards.get(approval_id);
      if (!card?.charge)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This card doesn't pay for anything.",
        });
      if (!this.registered.has(device_id))
        return answer({ registered: false, charge: card.charge });
      this.issued += 1;
      const id = `challenge-${this.issued}`;
      const challenge = btoa(JSON.stringify({ card: approval_id, device: device_id, id }));
      this.challenges.set(id, { cardId: approval_id, challenge });
      answer({ registered: true, charge: card.charge, challenge_id: id, challenge });
    },
    "passkey.register": ({ device_id, public_key }, { answer, refuse }) => {
      if (this.registered.has(device_id))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "This computer already has a passkey for purchases.",
        });
      this.registered.set(device_id, public_key);
      answer({ registered: true });
    },
  };

  /** Why the engine refuses a yes on `card` carrying `passkey`; null when it pays. */
  refusal(
    card: ApprovalCard,
    passkey: PasskeyAssertion | null | undefined,
  ): RpcFailure["error"] | null {
    if (!card.charge) return null;
    if (!passkey)
      return { code: RPC_ERROR_CODES.NEEDS_A_PASSKEY, message: "Approve this with your passkey." };
    const issued = this.challenges.get(passkey.challenge_id);
    this.challenges.delete(passkey.challenge_id);
    if (issued?.cardId === card.id && passkey.signature === signatureOver(issued.challenge))
      return null;
    return {
      code: RPC_ERROR_CODES.INVALID_PARAMS,
      message: "Your passkey didn't sign this purchase, so nothing was paid. Approve it again.",
    };
  }
}

/** window.atlas.passkey on a Mac with Touch ID: `made` once created, `cancelling` makes the user
 * cancel each Touch ID prompt, `unavailable` a computer that can't hold one, `breaking` makes
 * creating one throw (main's handler failing); `signed` every challenge signed. */
export class FakePasskeyBridge {
  made = false;
  cancelling = false;
  unavailable = false;
  breaking = false;
  readonly signed: string[] = [];

  readonly bridge: NonNullable<AtlasBridge["passkey"]> = {
    create: async () => {
      if (this.breaking) throw new Error("Error invoking remote method 'atlas:passkey-create'");
      if (this.unavailable) return this.refused("unavailable");
      this.made = true;
      return { ok: true, publicKey: "cHVibGljLWtleQ==", algorithm: "es256" };
    },
    sign: async (challenge) => {
      if (this.unavailable) return this.refused("unavailable");
      if (!this.made) return this.refused("no_passkey");
      if (this.cancelling) return this.refused("cancelled");
      this.signed.push(challenge);
      return { ok: true, signature: signatureOver(challenge) };
    },
  };

  private refused(why: PasskeyFailure): { ok: false; why: PasskeyFailure } {
    return { ok: false, why };
  }
}
