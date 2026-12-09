// Documents in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  documents: {
    loads: "lazy",
    view: () => import("./DocumentsPage").then((page) => page.DocumentsPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    documents: typeof pages.documents;
  }
}
