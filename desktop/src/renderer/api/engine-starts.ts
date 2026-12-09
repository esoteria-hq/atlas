// An area's starts as the engine keeps them (`can.list`, `can.pin`, `can.unpin`): the area page's
// ready-made sentences, with what the user pinned, when each came to Atlas and when a chat was last
// started with it, the same on every Mac.
import type { CanListResult } from "../../contract/generated";
import { answerOf, type EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type { WorkArea } from "./financial";

export interface StartsApi {
  /** A work area's starts (`can.list`), with what is pinned and when each came and was used. */
  starts(area: WorkArea): Promise<CanListResult>;
  /** Pins a start on its area's page, or unpins it; the area's starts as they now read. A fifth
   * pin is refused. */
  pinStart(area: WorkArea, id: string, pinned: boolean): Promise<CanListResult>;
}

export const engineStarts = (engine: EngineClient): StartsApi => ({
  starts: (area) => engine.request("can.list", { area }),
  pinStart: async (area, id, pinned) =>
    answerOf(await engine.once(pinned ? "can.pin" : "can.unpin", { area, id })),
});

export const startsApi = defineEngineApi<StartsApi>("starts", engineStarts);

export function useStartsApi(): StartsApi {
  return useEngineApi(startsApi);
}
