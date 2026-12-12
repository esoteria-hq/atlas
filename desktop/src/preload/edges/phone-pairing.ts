// window.atlas.phonePairing. Main answers in main/phone-pairing.ts.
import type { DeviceList, PhoneCode } from "../../shared/phone-pairing";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    phonePairing?: {
      list(): Promise<DeviceList>;
      issue(address: string): Promise<PhoneCode>;
      revoke(id: string): Promise<void>;
    };
  }
}

export const phonePairingEdge = edge("phonePairing", {
  list: invoke("atlas:paired-devices"),
  issue: invoke("atlas:phone-code", 1),
  revoke: invoke("atlas:revoke-device", 1),
});
