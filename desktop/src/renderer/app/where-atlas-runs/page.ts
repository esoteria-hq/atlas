// Connect to Atlas on another computer, Welcome's takeover, in the main window's first chunk.
import type { PageFile } from "../window-pages";
import { ConnectElsewhere } from "./ConnectElsewhere";

export const pages = {
  connectElsewhere: { loads: "first-chunk", view: ConnectElsewhere },
} satisfies PageFile;

declare module "../../lib/nav-places" {
  interface Places {
    connectElsewhere: typeof pages.connectElsewhere;
  }
}
