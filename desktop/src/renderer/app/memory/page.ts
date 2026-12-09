// What Atlas knows in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  memory: { loads: "lazy", view: () => import("./MemoryPage").then((page) => page.MemoryPage) },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    memory: typeof pages.memory;
  }
}
