// window.atlas.files: a file saved to the user's Downloads. Main answers in main/downloads.ts
// (`answerFiles`).
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    files: {
      /** Saves a file to the user's Downloads; false when it couldn't. */
      saveToDownloads(name: string, bytes: Uint8Array): Promise<boolean>;
    };
  }
}

export const filesEdge = edge("files", {
  saveToDownloads: invoke("atlas:save-download", 2),
});
