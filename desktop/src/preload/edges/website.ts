// window.atlas.voice and .browserAlerts: the website's alone (web/voice.ts, web/alerts.ts); the
// desktop's voice is its keys and its notifications are main's, so the app leaves both out.
import type { BrowserAlertsBridge, VoiceBridge } from "../bridge";
import { absent, edge } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** At the website alone (web/voice.ts); the desktop's voice is its keys. */
    voice?: VoiceBridge;
    /** At the website alone (web/alerts.ts); the desktop's notifications are main's. */
    browserAlerts?: BrowserAlertsBridge;
  }
}

export const voiceEdge = edge("voice", absent);

export const browserAlertsEdge = edge("browserAlerts", absent);
