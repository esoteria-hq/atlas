// The moments a window's engine socket may have died without a close (wake, network back, window in
// front).
import { useEffect } from "react";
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

/** Checks `engine`'s socket on wake, reconnect, and visibility changes while mounted. */
export function useCheckOnWake(engine: Pick<EngineClient, "checkNow">): void {
  useEffect(() => checkOnWake(engine), [engine]);
}
