// window.atlas.power: the computer waking, as main hears it. Main tells it from main/wake.ts.
import { edge, event } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The computer, as main hears it (`main/wake.ts`). Absent at the website, whose page hears
     * only its own network and foreground. */
    power?: {
      /** Each wake from sleep, or unlock of the screen; returns the unsubscribe. */
      onWake(listener: () => void): () => void;
    };
  }
}

export const powerEdge = edge("power", { onWake: event("atlas:wake") });
