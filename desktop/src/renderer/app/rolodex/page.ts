// The Rolodex in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  rolodex: { loads: "lazy", view: () => import("./RolodexPage").then((page) => page.RolodexPage) },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    rolodex: typeof pages.rolodex;
  }
}
