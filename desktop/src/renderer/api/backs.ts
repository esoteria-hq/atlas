// Capabilities this Atlas instance backs beyond its core reads.
import { defineEngineApi, useEngineApi } from "./engine-api";

/** What this Atlas backs, so a control that could only fail isn't drawn. `proactivity`: documents
 * and reminders; `briefs`: retained morning/pre/post brief documents served by the engine. */
export interface Backs {
  proactivity: boolean;
  briefs?: boolean;
}

export const backsApi = defineEngineApi<Backs>("backs", () => ({
  proactivity: import.meta.env.DEV,
  briefs: true,
}));

export function useBacks(): Backs {
  return useEngineApi(backsApi);
}
