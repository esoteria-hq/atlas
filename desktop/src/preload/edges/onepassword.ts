// window.atlas.onepassword: local 1Password app and CLI detection. Main answers in
// main/onepassword/edge.ts via main/device/local-connectors.ts.
import type { OnePasswordDeviceDetection } from "../../shared/onepassword";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    onepassword?: {
      detect(): Promise<OnePasswordDeviceDetection>;
    };
  }
}

export const onepasswordEdge = edge("onepassword", {
  detect: invoke("atlas:onepassword-detect"),
});
