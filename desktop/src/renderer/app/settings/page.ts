// Settings in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  settings: {
    loads: "lazy",
    view: () => import("./SettingsPage").then((page) => page.SettingsPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    settings: typeof pages.settings;
  }
}
