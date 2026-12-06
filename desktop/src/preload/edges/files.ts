// window.atlas.files: a file saved to the user's Downloads, and shown there in its folder. Main
// answers in main/downloads.ts (`answerFiles`).
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    files: {
      /** Saves a file to the user's Downloads: where the copy is (on the website, which can't
       * know, the name the browser was given), or null when it couldn't. */
      saveToDownloads(name: string, bytes: Uint8Array): Promise<string | null>;
      /** Shows a copy `saveToDownloads` saved, selected in its folder (Finder on a Mac): whether
       * it could. The website has none: a browser shows no folder. */
      showDownload?(path: string): Promise<boolean>;
    };
  }
}

export const filesEdge = edge("files", {
  saveToDownloads: invoke("atlas:save-download", 2),
  showDownload: invoke("atlas:show-download", 1),
});
