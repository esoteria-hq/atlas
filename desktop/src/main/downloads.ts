// Download (old Atlas apps/desktop/src/main `downloadFile`): a file Atlas made, saved to the rep's
// Downloads under its own name; one already there is never written over ("name (1).pdf").
import { writeFile } from "node:fs/promises";
import { basename, extname, join } from "node:path";
import { filesEdge } from "../preload/edges/files";
import { answer } from "./answer";

/** Saves `bytes` as `name` in `folder`; false when it couldn't. */
export async function saveToDownloads(
  folder: string,
  name: string,
  bytes: Uint8Array,
): Promise<boolean> {
  // Only the name itself: a path in it never reaches outside the folder.
  // Characters and trailing dots or spaces Windows can't hold in a name become safe on every platform.
  const own =
    basename(name.replace(/\\/g, "/"))
      .replace(/[<>:"|?*\p{Cc}]/gu, "_")
      .replace(/[. ]+$/, "") || "file";
  const ext = extname(own);
  const stem = own.slice(0, own.length - ext.length);
  // "wx" fails on a name already taken, so the next number is tried instead.
  for (let n = 0; n < 1000; n++) {
    const path = join(folder, n === 0 ? own : `${stem} (${n})${ext}`);
    try {
      await writeFile(path, bytes, { flag: "wx" });
      return true;
    } catch (error) {
      if (!(error instanceof Error && "code" in error && error.code === "EEXIST")) return false;
    }
  }
  return false;
}

/** window.atlas.files (preload/edges/files.ts), into this computer's Downloads. */
export function answerFiles(downloads: () => string): void {
  answer(filesEdge, {
    saveToDownloads: (_event, name: string, bytes: Uint8Array) =>
      saveToDownloads(downloads(), name, bytes),
  });
}
