// Tell us: a few words the user writes to Esoteria, under one request key per note so it never goes
// twice.
import type { EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

export const MOST_WORDS = 2000;

export type FeedbackFromEngine = "tellUs";

export interface FeedbackSources {
  /** Sends the user's note; rejects when the engine didn't keep it, or when `cancel` aborted
   * while it waited for Atlas's connection, and then it never goes. */
  tellUs(words: string, cancel?: AbortSignal): Promise<void>;
}

export function feedbackSources(engine: EngineClient): Pick<AtlasSources, FeedbackFromEngine> {
  return {
    tellUs: async (words, cancel) => {
      await engine.once("feedback.send", { words }, cancel && { cancel });
    },
  };
}
