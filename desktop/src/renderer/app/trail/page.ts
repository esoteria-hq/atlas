// What Atlas did in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  trail: { loads: "lazy", view: () => import("./TrailPage").then((page) => page.TrailPage) },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    trail: typeof pages.trail;
  }
}
