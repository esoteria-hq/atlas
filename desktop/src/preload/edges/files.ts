// window.atlas.files: a file saved to the user's Downloads. Main answers in main/downloads.ts.
import { edge, invoke } from "../edge";

export interface BatchDownloadFile {
  name: string;
  bytes: Uint8Array;
}

export interface BatchDownloadResult {
  folder: string;
  saved: number;
}

declare module "../bridge" {
  interface AtlasBridge {
    files: {
      /** On the website, which can't know where the copy went, the name the browser was given. */
      saveToDownloads(name: string, bytes: Uint8Array): Promise<string | null>;
      /** Saves a set of files into a unique subfolder of Downloads. Absent on the website. */
      saveBatchToDownloads?(
        folderName: string,
        files: readonly BatchDownloadFile[],
      ): Promise<BatchDownloadResult | null>;
      /** The website has none: a browser shows no folder. */
      showDownload?(path: string): Promise<boolean>;
    };
  }
}

export const filesEdge = edge("files", {
  saveToDownloads: invoke("atlas:save-download", 2),
  saveBatchToDownloads: invoke("atlas:save-download-batch", 2),
  showDownload: invoke("atlas:show-download", 1),
});
