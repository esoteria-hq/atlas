// A session in the main window, in its first chunk (app/window-pages.ts).
import type { PageFile } from "../window-pages";
import { SessionPage } from "./SessionPage";

export const pages = {
  session: { loads: "first-chunk", view: SessionPage },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    session: typeof pages.session;
  }
}
