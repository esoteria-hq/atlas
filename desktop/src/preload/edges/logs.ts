// window.atlas.logs: what Help, Send logs to Esoteria came to, for the main window to say. Main
// tells it from main/index.ts (`sendLogs`, over main/desktop-logs.ts).
import { edge, event } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The desktop's log sent to Esoteria. Absent in the website, which keeps no log. */
    logs?: {
      /** Each sentence saying how a send went, as main tells it; returns the unsubscribe. */
      onSent(listener: (said: string) => void): () => void;
    };
  }
}

export const logsEdge = edge("logs", {
  onSent: event("logs:sent"),
});
