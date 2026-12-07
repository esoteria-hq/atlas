// The website's clock, `rep.clock` (allow-word: rep): each time its socket opens it says the
// browser's time zone, so the user's zone follows them with only a browser.
import type { EngineClient } from "../api";
import { onTheWeb } from "../lib/platform";

export function websiteClock(engine: EngineClient): () => void {
  if (!onTheWeb()) return () => undefined;
  return engine.onState((state) => {
    if (state !== "open") return;
    const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (timezone) void engine.once("rep.clock", { timezone }).catch(() => undefined);
  });
}
