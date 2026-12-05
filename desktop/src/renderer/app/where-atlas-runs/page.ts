// Connect to Atlas on another computer, Welcome's takeover, in the main window's first chunk
// (app/window-pages.ts), as Welcome is.
import type { PageFile } from "../window-pages";
import { ConnectElsewhere } from "./ConnectElsewhere";

export const pages = {
  connectElsewhere: { loads: "first-chunk", view: ConnectElsewhere },
} satisfies PageFile;

declare module "../shell/nav" {
  interface Places {
    connectElsewhere: typeof pages.connectElsewhere;
  }
}
