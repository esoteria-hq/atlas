// Download (old Atlas apps/desktop/src/main `downloadFile`): a file Atlas made, saved to the user's
// Downloads under its own name; one already there is never written over.
import { mkdir, stat, writeFile } from "node:fs/promises";
import { basename, dirname, extname, join, resolve } from "node:path";
import { shell } from "electron";
import {
  filesEdge,
  type BatchDownloadFile,
  type BatchDownloadResult,
} from "../preload/edges/files";
import { answer } from "./answer";

const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

/** Turns an untrusted file or folder name into a single safe path segment across macOS/Windows. */
export function sanitizeDownloadName(name: string, fallback = "file"): string {
  const cleaned = basename(name.replace(/\\/g, "/"))
    .replace(/[<>:"|?*\p{Cc}]/gu, "_")
    .replace(/[. ]+$/, "");
  let own = !cleaned || cleaned === "." || cleaned === ".." ? fallback : cleaned;
  // Strip trailing dots/spaces on non-dotfile stems so Windows/macOS extensions stay intact.
  if (!own.startsWith(".")) {
    const ext = extname(own);
    if (ext) {
      const stem = own.slice(0, own.length - ext.length).replace(/[. ]+$/, "");
      own = `${stem || fallback}${ext}`;
    }
  }
  const head = own.split(".")[0]?.trimEnd() ?? "";
  if (WINDOWS_RESERVED.test(head)) own = `_${own}`;
  return own;
}

export async function saveToDownloads(
  folder: string,
  name: string,
  bytes: Uint8Array,
): Promise<string | null> {
  const own = sanitizeDownloadName(name);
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

function isBatchFile(value: unknown): value is BatchDownloadFile {
  return (
    typeof value === "object" &&
    value !== null &&
    "name" in value &&
    typeof value.name === "string" &&
    "bytes" in value &&
    value.bytes instanceof Uint8Array
  );
}

/** Saves a batch of files into a unique subfolder of `baseFolder`, never overwriting existing
 * folders or duplicate filenames within the batch. */
export async function saveBatchToDownloads(
  baseFolder: string,
  folderName: string,
  files: readonly BatchDownloadFile[],
): Promise<BatchDownloadResult | null> {
  if (!Array.isArray(files) || files.length === 0) return null;
  const safeFolder = sanitizeDownloadName(
    typeof folderName === "string" ? folderName : "",
    "Atlas Library",
  );
  let batchDir: string | null = null;
  for (let n = 0; n < 1000; n++) {
    const candidate = join(baseFolder, n === 0 ? safeFolder : `${safeFolder} (${n})`);
    try {
      await mkdir(candidate, { recursive: false });
      batchDir = candidate;
      break;
    } catch (error) {
      if (!(error instanceof Error && "code" in error && error.code === "EEXIST")) return null;
    }
  }
  if (!batchDir) return null;
  let saved = 0;
  for (const item of files as readonly unknown[]) {
    if (!isBatchFile(item)) continue;
    const written = await saveToDownloads(batchDir, item.name, item.bytes);
    if (written) saved += 1;
  }
  return { folder: batchDir, saved };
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
    saveBatchToDownloads: (_event, folderName: string, files: readonly BatchDownloadFile[]) =>
      saveBatchToDownloads(downloads(), folderName, files),
    showDownload: (_event, path: unknown) =>
      showDownload(downloads(), path, (shown) => shell.showItemInFolder(shown)),
  });
}
