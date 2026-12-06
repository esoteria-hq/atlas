// Download (old Atlas apps/desktop/src/main `downloadFile`): a file Atlas made, saved to the rep's
// Downloads under its own name; one already there is never written over ("name (1).pdf"). The
// saved copy can then be shown in its folder.
import { stat, writeFile } from "node:fs/promises";
import { basename, dirname, extname, join, resolve } from "node:path";
import { shell } from "electron";
import { filesEdge } from "../preload/edges/files";
import { answer } from "./answer";

/** Saves `bytes` as `name` in `folder`: the path it wrote, or null when it couldn't. */
export async function saveToDownloads(
  folder: string,
  name: string,
  bytes: Uint8Array,
): Promise<string | null> {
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
      return path;
    } catch (error) {
      if (!(error instanceof Error && "code" in error && error.code === "EEXIST")) return null;
    }
  }
  return null;
}

/** Shows `path` selected in its folder, when it is a file directly in `folder`: the window may
 * ask only for a copy it saved there, never for any other place on this computer. */
export async function showDownload(
  folder: string,
  path: unknown,
  show: (path: string) => void,
): Promise<boolean> {
  if (typeof path !== "string" || dirname(resolve(path)) !== resolve(folder)) return false;
  const found = await stat(path).catch(() => null);
  if (!found?.isFile()) return false;
  show(resolve(path));
  return true;
}

/** window.atlas.files (preload/edges/files.ts), into this computer's Downloads. */
export function answerFiles(downloads: () => string): void {
  answer(filesEdge, {
    saveToDownloads: (_event, name: string, bytes: Uint8Array) =>
      saveToDownloads(downloads(), name, bytes),
    showDownload: (_event, path: unknown) =>
      showDownload(downloads(), path, (shown) => shell.showItemInFolder(shown)),
  });
}
