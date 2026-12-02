// The moments a window's engine socket may have died without a close, so the client checks it
// at once (`EngineClient.checkNow`) instead of waiting out its heartbeat: the computer waking
// from sleep or its screen unlocked (main's `power.onWake`; absent at the website), the network
// back or changed (`online`), and the window back in front (shown, or focused).
import type { EngineClient } from "../../shared/engine-client";

/** Checks `engine`'s socket at each such moment until the returned stop is called. */
export function checkOnWake(engine: Pick<EngineClient, "checkNow">): () => void {
  const check = () => engine.checkNow();
  const shown = () => {
    if (document.visibilityState === "visible") check();
  };
  const stopWake = window.atlas.power?.onWake(check);
  window.addEventListener("online", check);
  window.addEventListener("focus", check);
  document.addEventListener("visibilitychange", shown);
  return () => {
    stopWake?.();
    window.removeEventListener("online", check);
    window.removeEventListener("focus", check);
    document.removeEventListener("visibilitychange", shown);
  };
}
