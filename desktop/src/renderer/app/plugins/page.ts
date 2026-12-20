// Plugins in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  plugins: {
    loads: "lazy",
    view: () => import("./PluginsPage").then((page) => page.PluginsPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    plugins: typeof pages.plugins;
  }
}
