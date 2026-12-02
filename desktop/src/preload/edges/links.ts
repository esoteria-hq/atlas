// window.atlas.links: a web, mail or Drive link opened in the user's own browser or mail app.
// Main answers in main/links.ts (`answerLinks`).
import { edge, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    links: {
      /** Opens a web or mail link in the user's browser or mail app; anything else goes nowhere. */
      open(url: string): void;
      /** Opens a Drive file in the user's browser, where they are signed in (Open in {app}); a link
       * that isn't on its provider's own host (`main/links.ts`) goes nowhere. */
      openDriveFile(link: string): void;
    };
  }
}

export const linksEdge = edge("links", {
  open: send("atlas:open-link", 1),
  openDriveFile: send("atlas:open-drive-file", 1),
});
