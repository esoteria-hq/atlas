// window.atlas.reach: main's one state of how far Atlas is out of reach. Main answers and tells it
// in main/window-reach.ts.
import type { SocketConnectionState } from "../../shared/chat-socket";
import type { Reach } from "../../shared/reach";
import { edge, event, invoke, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** How far Atlas is out of reach: main's one state (`shared/reach.ts`), which the tray reads
     * too. The window owns its chat socket and reports each move of it here, never deciding the
     * banner itself. */
    reach: {
      now(): Promise<Reach>;
      onChange(listener: (reach: Reach) => void): () => void;
      report(state: SocketConnectionState): void;
      /** Why Atlas on this computer stopped as it started, in the words it left, and when it
       * left them; null when it left none or runs elsewhere (main/engine-cant-start.ts). */
      cantStart(): Promise<{ said: string; at: number } | null>;
    };
  }
}

export const reachEdge = edge("reach", {
  now: invoke("atlas:reach"),
  onChange: event("atlas:reach-changed"),
  report: send("atlas:reach-report", 1),
  cantStart: invoke("atlas:engine-cant-start"),
});
