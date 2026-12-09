// The Calendar in the main window, loaded when first wanted (app/window-pages.ts).
import type { PageFile } from "../window-pages";

export const pages = {
  calendar: {
    loads: "lazy",
    view: () => import("./CalendarPage").then((page) => page.CalendarPage),
  },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    calendar: typeof pages.calendar;
  }
}
