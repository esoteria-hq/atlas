// The Code workspace route (`code`), lazy-loaded in the main window (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  code: {
    loads: "lazy",
    view: () => import("./CodeWorkspacePage").then((m) => m.CodeWorkspacePage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    code: typeof pages.code;
  }
}
