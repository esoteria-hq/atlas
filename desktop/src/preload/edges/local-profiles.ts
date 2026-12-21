// window.atlas.localProfiles: local Atlas profiles on this computer. Main answers in
// main/local-profiles.ts.
import type { LocalProfileActionResult, LocalProfilesState } from "../../shared/local-profiles";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Absent in the website, which runs on Esoteria's server alone. */
    localProfiles?: {
      list(): Promise<LocalProfilesState>;
      create(name: string): Promise<LocalProfileActionResult>;
      rename(id: string, name: string): Promise<LocalProfileActionResult>;
      switchTo(id: string): Promise<LocalProfileActionResult>;
    };
  }
}

export const localProfilesEdge = edge("localProfiles", {
  list: invoke("atlas:local-profiles-list"),
  create: invoke("atlas:local-profiles-create", 1),
  rename: invoke("atlas:local-profiles-rename", 2),
  switchTo: invoke("atlas:local-profiles-switch-to", 1),
});
