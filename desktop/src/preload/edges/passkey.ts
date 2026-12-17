// window.atlas.passkey: this computer's passkey, for approving what spends. Main answers in
// main/passkey.ts (`answerPasskey`).
import type { PasskeyMade, PasskeySigned, SecurityKeySelection } from "../bridge";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** This computer's passkey for approving purchases (main/passkey.ts); absent at the website,
     * where nothing that spends can be approved. */
    passkey?: {
      /** Makes it, or answers the one this computer has: Touch ID guards its every use. */
      create(): Promise<PasskeyMade>;
      /** Asks for Touch ID naming what the challenge pays (main reads it from the challenge, not
       * from the page), then signs the challenge's exact bytes. */
      sign(challenge: string): Promise<PasskeySigned>;
      /** Lists/selects a WebAuthn security-key credential with a bounded no-key timeout. */
      selectSecurityKey?(rpId: string, timeoutMs?: number): Promise<SecurityKeySelection>;
    };
  }
}

export const passkeyEdge = edge("passkey", {
  create: invoke("atlas:passkey-create"),
  sign: invoke("atlas:passkey-sign", 1),
  selectSecurityKey: invoke("atlas:passkey-webauthn-select", 2),
});
