// window.atlas.pageCopy: the files that hold the page copy here. Main answers in
// main/page-copy-files.ts.
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** The page copy's files; absent at the website, which keeps none. */
    pageCopy?: {
      /** Deletes IndexedDB's files, which hold only the page copy, so emptying the copy leaves none
       * of its words on this computer's disk: clearing its records alone leaves them in the files. */
      erase(): Promise<void>;
    };
  }
}

export const pageCopyEdge = edge("pageCopy", { erase: invoke("atlas:page-copy-erase") });
