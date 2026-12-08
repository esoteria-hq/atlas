// window.atlas.whereAtlasRuns: which computer the app's Atlas runs on. Main answers in
// main/where-atlas-runs.ts.
import type { AtlasPlace, Connected, SavedComputer } from "../../shared/where-atlas-runs";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Absent in the website, which runs on Esoteria's server alone. */
    whereAtlasRuns?: {
      place(): Promise<AtlasPlace>;
      /** Checks the Atlas the code names answers with its key and takes this app, and only then
       * points the app at it; reopen Atlas after an ok. */
      connect(code: string): Promise<Connected>;
      /** Points the app at the Atlas set up on this computer again ("switched": reopen Atlas), or
       * says none is here ("none-here": set it up here). */
      switchToThisComputer(): Promise<"switched" | "none-here">;
      /** Previously saved remote self-hosted computers, without tokens. */
      saved?(): Promise<SavedComputer[]>;
      /** Switch to a saved remote computer by its serverUrl; reopen Atlas after an ok. */
      switchTo?(serverUrl: string): Promise<Connected>;
      /** Remove a saved remote computer and its stored token. */
      removeSaved?(serverUrl: string): Promise<void>;
    };
  }
}

export const whereAtlasRunsEdge = edge("whereAtlasRuns", {
  place: invoke("atlas:where-atlas-runs-place"),
  connect: invoke("atlas:where-atlas-runs-connect", 1),
  switchToThisComputer: invoke("atlas:where-atlas-runs-switch-to-this-computer"),
  saved: invoke("atlas:where-atlas-runs-saved"),
  switchTo: invoke("atlas:where-atlas-runs-switch-to", 1),
  removeSaved: invoke("atlas:where-atlas-runs-remove-saved", 1),
});
