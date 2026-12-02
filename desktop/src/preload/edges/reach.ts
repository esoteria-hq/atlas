// window.atlas.reach: how far Atlas is out of reach, main's one state. Main answers and tells it
// in main/window-reach.ts (`followWindowSocket`).
import type { ConnectionState } from "../../shared/chat-socket";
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
      report(state: ConnectionState): void;
    };
  }
}

export const reachEdge = edge("reach", {
  now: invoke("atlas:reach"),
  onChange: event("atlas:reach-changed"),
  report: send("atlas:reach-report", 1),
});
