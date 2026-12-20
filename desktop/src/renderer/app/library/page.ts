// Library in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  library: {
    loads: "lazy",
    view: () => import("./LibraryPage").then((page) => page.LibraryPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    library: typeof pages.library;
  }
}
