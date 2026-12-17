// A copy of one of the user's files put in their Downloads, saved by main, never over another file.
import type { CanvasView, DriveFileView } from "../../../contract/generated";
import type { BatchDownloadFile } from "../../../preload/edges/files";
import { appTheme } from "../../lib/app-theme";
import type { Downloaded, FilesApi } from "../../api/files";
import { toast } from "../../components/toast";
import { sourcesForFrame } from "./canvas-live";
import { DRIVE } from "./DriveFileKey";

export interface DownloadableItem {
  id: string;
  name: string;
  kind?: string;
  driveFile?: DriveFileView | null;
  drive?: { file: DriveFileView } | null;
}

export const isCanvas = (file: { kind?: string } | null | undefined): boolean =>
  file?.kind === "canvas";

/** The Download key's words, or null: a Canvas downloads as a PDF, which a browser can't make. */
export function downloadWords(file: { kind?: string } | null | undefined): string | null {
  if (!isCanvas(file)) return "Download";
  return window.atlas.canvases.savePdf ? "Download PDF" : null;
}

/** Where the copy is once it is in Downloads; null when it isn't. */
export async function downloadFile(
  files: FilesApi,
  file: DownloadableItem,
): Promise<string | null> {
  if (isCanvas(file)) return downloadCanvas(files, file.id);
  if (file.kind === "doc") return downloadDoc(files, file.id);
  const got = await files.fileDownload(file.id).catch(() => null);
  const saved = got
    ? await window.atlas.files.saveToDownloads(got.name || file.name, got.bytes).catch(() => null)
    : null;
  const driveFile = file.drive?.file ?? file.driveFile;
  toast(saved && got ? savedWords(got, driveFile) : "Atlas couldn't save it to Downloads.");
  return saved;
}

/** Downloads a batch of items into one unique Downloads folder on desktop, or one by one on web. */
export async function downloadBatch(
  files: FilesApi,
  items: readonly DownloadableItem[],
  folderName = "Atlas Library",
): Promise<{ saved: number; failed: number; folder: string | null }> {
  if (items.length === 0) return { saved: 0, failed: 0, folder: null };
  const canvases: DownloadableItem[] = [];
  const byteItems: DownloadableItem[] = [];
  for (const item of items) {
    if (isCanvas(item)) canvases.push(item);
    else byteItems.push(item);
  }
  const fetched = await Promise.all(byteItems.map((item) => fetchItemBytes(files, item)));
  const collected: BatchDownloadFile[] = [];
  let saved = 0;
  let failed = 0;
  let folder: string | null = null;
  for (const entry of fetched) {
    if (entry) collected.push(entry);
    else failed += 1;
  }
  if (collected.length > 0) {
    const saveBatch = window.atlas.files.saveBatchToDownloads;
    if (saveBatch) {
      const result = await saveBatch(folderName, collected).catch(() => null);
      if (result) {
        saved += result.saved;
        failed += collected.length - result.saved;
        folder = result.folder;
      } else {
        failed += collected.length;
      }
    } else {
      for (const entry of collected) {
        const path = await window.atlas.files
          .saveToDownloads(entry.name, entry.bytes)
          .catch(() => null);
        if (path) saved += 1;
        else failed += 1;
      }
    }
  }
  for (const canvas of canvases) {
    const path = await saveCanvasPdf(files, canvas.id);
    if (path) saved += 1;
    else failed += 1;
  }
  toast(batchSavedWords(saved, failed, folder, items.length));
  return { saved, failed, folder };
}

async function fetchItemBytes(
  files: FilesApi,
  item: DownloadableItem,
): Promise<BatchDownloadFile | null> {
  if (item.kind === "doc") {
    const doc = await files.doc(item.id).catch(() => null);
    if (!doc) return null;
    const title = doc.title || item.name;
    return { name: `${title}.md`, bytes: new TextEncoder().encode(doc.body) };
  }
  const got = await files.fileDownload(item.id).catch(() => null);
  if (!got) return null;
  return { name: got.name || item.name, bytes: got.bytes };
}

async function saveCanvasPdf(files: FilesApi, fileId: string): Promise<string | null> {
  const canvas = await files.canvas(fileId).catch(() => null);
  if (!canvas) return null;
  return (
    window.atlas.canvases.savePdf?.({
      fileId: canvas.file_id,
      module: canvas.module,
      theme: appTheme(),
      title: canvas.title,
      sources: sourcesForFrame(canvas.sources ?? []),
      pictures: await picturesOf(files, canvas),
    }) ?? Promise.resolve(null)
  ).catch(() => null);
}

async function downloadCanvas(files: FilesApi, fileId: string): Promise<string | null> {
  const saved = await saveCanvasPdf(files, fileId);
  toast(saved ? "Saved to Downloads as a PDF." : "Atlas couldn't save it to Downloads.");
  return saved;
}

async function downloadDoc(files: FilesApi, fileId: string): Promise<string | null> {
  const doc = await files.doc(fileId).catch(() => null);
  const saved =
    doc &&
    (await window.atlas.files
      .saveToDownloads(`${doc.title}.md`, new TextEncoder().encode(doc.body))
      .catch(() => null));
  toast(saved ? "Saved to Downloads." : "Atlas couldn't save it to Downloads.");
  return saved;
}

async function picturesOf(files: FilesApi, canvas: CanvasView): Promise<Record<string, string>> {
  const read = await Promise.all(
    (canvas.images ?? []).map(async ({ name }) => {
      const got = await files.canvasImage(canvas.canvas_id, name).catch(() => null);
      return got?.data && got.media_type
        ? [[name, `data:${got.media_type};base64,${got.data}`] as const]
        : [];
    }),
  );
  return Object.fromEntries(read.flat());
}

function batchSavedWords(
  saved: number,
  failed: number,
  folder: string | null,
  total: number,
): string {
  if (saved === 0) {
    return total === 1
      ? "Atlas couldn't save it to Downloads."
      : "Atlas couldn't save those files to Downloads.";
  }
  const unit = saved === 1 ? "file" : "files";
  const folderLeaf = folder?.split(/[\\/]/).filter(Boolean).at(-1);
  const place = folderLeaf ? `Downloads/${folderLeaf}` : "Downloads";
  if (failed > 0) return `Saved ${saved} ${unit} to ${place} (${failed} couldn't be saved).`;
  return `Saved ${saved} ${unit} to ${place}.`;
}

function savedWords(got: Downloaded, driveFile?: DriveFileView | null): string {
  const drive = DRIVE[driveFile?.provider ?? "google"];
  if (got.drive === "stale")
    return "Saved to Downloads. It's the version Atlas made, which may be out of date.";
  if (got.drive === "removed")
    return `Saved to Downloads. It's the version Atlas made: the file was removed from your ${drive}.`;
  return "Saved to Downloads.";
}
