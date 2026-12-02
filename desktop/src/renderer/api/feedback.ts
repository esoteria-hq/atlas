// Tell us (`feedback.send`): a few words the user writes to Esoteria from the rail, kept by the
// engine for the developer to read. One request key per note (`engine.once`), so a second press
// or a Try again after a lost answer never sends it twice.
import type { EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";

/** The most a note may hold, as the engine's contract allows. */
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
