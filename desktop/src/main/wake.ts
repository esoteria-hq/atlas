// The computer waking from sleep, or its screen unlocked: a moment the OS may have killed an
// engine socket without a close. Every window hears it (`atlas:wake`, `window.atlas.power`), and
// so do main's own connections, so each checks its socket at once (`EngineClient.checkNow`)
// rather than waiting out its heartbeat.
import { BrowserWindow, powerMonitor } from "electron";
import { tell } from "./answer";
import { powerEdge } from "../preload/edges/power";
import type { EngineClient } from "../shared/engine-client";

/** Tells every window, and `connections`, of each wake until the returned stop is called. */
export function tellOnWake(connections: readonly Pick<EngineClient, "checkNow">[]): () => void {
  const woke = () => {
    for (const window of BrowserWindow.getAllWindows())
      tell(window.webContents, powerEdge.part.onWake);
    for (const connection of connections) connection.checkNow();
  };
  powerMonitor.on("resume", woke);
  powerMonitor.on("unlock-screen", woke);
  return () => {
    powerMonitor.off("resume", woke);
    powerMonitor.off("unlock-screen", woke);
  };
}
