// Routines in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  routines: {
    loads: "lazy",
    view: () => import("./RoutinesPage").then((page) => page.RoutinesPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    routines: typeof pages.routines;
  }
}
