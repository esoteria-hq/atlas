// Make in the main window, loaded when first wanted (app/window-pages.ts; FIX-SPEC-R6 S2).
import type { PageFile } from "../window-pages";

export const pages = {
  make: {
    loads: "lazy",
    view: () => import("./MakePage").then((page) => page.MakePage),
  },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    make: typeof pages.make;
  }
}
