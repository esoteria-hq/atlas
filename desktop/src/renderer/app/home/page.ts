// Home in the main window, in its first chunk (app/window-pages.ts).
import type { PageFile } from "../window-pages";
import { HomeScreen } from "./HomeScreen";

export const pages = {
  home: { loads: "first-chunk", view: HomeScreen },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    home: typeof pages.home;
  }
}
