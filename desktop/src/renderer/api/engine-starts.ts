// An area's starts as the engine keeps them (`can.list`, `can.pin`, `can.unpin`): the area page's
// ready-made sentences, with what the user pinned, when each came to Atlas and when a chat was last
// started with it, the same on every Mac.
import { answerOf, type EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

export const engineStarts = (engine: EngineClient): Pick<AtlasSources, "starts" | "pinStart"> => ({
  starts: (area) => engine.request("can.list", { area }),
  pinStart: async (area, id, pinned) =>
    answerOf(await engine.once(pinned ? "can.pin" : "can.unpin", { area, id })),
});
