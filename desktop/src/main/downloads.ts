// Download (old Atlas apps/desktop/src/main `downloadFile`): a file Atlas made, saved to the user's
// Downloads under its own name; one already there is never written over.
import { stat, writeFile } from "node:fs/promises";
import { basename, dirname, extname, join, resolve } from "node:path";
import { shell } from "electron";
import { filesEdge } from "../preload/edges/files";
import { answer } from "./answer";

const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

export async function saveToDownloads(
  folder: string,
  name: string,
  bytes: Uint8Array,
): Promise<string | null> {
  // Characters, trailing dots/spaces, and reserved DOS device names Windows rejects become safe
  // on every platform.
  let own =
    basename(name.replace(/\\/g, "/"))
      .replace(/[<>:"|?*\p{Cc}]/gu, "_")
      .replace(/[. ]+$/, "") || "file";
  const initialExt = extname(own);
  const initialStem = own.slice(0, own.length - initialExt.length);
  if (WINDOWS_RESERVED.test(initialStem)) own = `_${own}`;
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

export function answerFiles(downloads: () => string): void {
  answer(filesEdge, {
    saveToDownloads: (_event, name: string, bytes: Uint8Array) =>
      saveToDownloads(downloads(), name, bytes),
    showDownload: (_event, path: unknown) =>
      showDownload(downloads(), path, (shown) => shell.showItemInFolder(shown)),
  });
}
