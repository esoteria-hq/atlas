// window.atlas.platform and .developer: what this computer and this install are, read once as
// the window loads. Main answers developer in main/developer.ts (`serveDeveloper`).
import { custom, edge, sync } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    platform: string;
    /** Developer mode: what only the team sees (a run's costs); off on every user's install (main/developer.ts). */
    developer?: boolean;
  }
}

export const platformEdge = edge(
  "platform",
  custom((pipe) => pipe.platform),
);

const developerOn = sync<boolean>("atlas:developer");
export const developerEdge = edge(
  "developer",
  custom((pipe) => pipe.sendSync(developerOn) === true),
  { on: developerOn },
);
