// Make in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  make: {
    loads: "lazy",
    view: () => import("./MakePage").then((page) => page.MakePage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    make: typeof pages.make;
  }
}
