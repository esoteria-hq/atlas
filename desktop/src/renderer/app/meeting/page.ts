// A meeting's page in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  meeting: { loads: "lazy", view: () => import("./MeetingPage").then((page) => page.MeetingPage) },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    meeting: typeof pages.meeting;
  }
}
