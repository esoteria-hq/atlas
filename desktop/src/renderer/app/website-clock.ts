// The website's clock (`rep.clock`): each time its socket opens, it says the zone the browser's
// clock is in, so the rep's time zone follows a rep who travels with only a browser, as it does a
// computer's on the device line. Nothing on the desktop, whose computer says it there.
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
