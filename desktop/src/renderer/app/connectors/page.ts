// Connectors in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  connectors: {
    loads: "lazy",
    view: () => import("./ConnectorsPage").then((page) => page.ConnectorsPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    connectors: typeof pages.connectors;
  }
}
