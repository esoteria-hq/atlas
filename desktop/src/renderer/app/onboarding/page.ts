// The onboarding and Let Atlas back in takeovers, in the main window's first chunk (app/window-pages.ts).
import type { PageFile } from "../window-pages";
import { Onboarding } from "./Onboarding";
import { LetAtlasBackIn } from "./LetAtlasBackIn";

export const pages = {
  onboarding: { loads: "first-chunk", view: Onboarding },
  grants: { loads: "first-chunk", view: LetAtlasBackIn },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    onboarding: typeof pages.onboarding;
    grants: typeof pages.grants;
  }
}
