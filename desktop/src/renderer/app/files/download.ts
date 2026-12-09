// A copy of one of the user's files put in their Downloads, saved by main, never over another file.
import type { CanvasView, DriveFileView } from "../../../contract/generated";
import { appTheme } from "../../lib/app-theme";
import type { Downloaded } from "../../api/files";
import type { AtlasSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { sourcesForFrame } from "./canvas-live";
import { DRIVE } from "./DriveFileKey";

export const isCanvas = (file: { kind?: string } | null | undefined): boolean =>
  file?.kind === "canvas";

/** The Download key's words, or null: a Canvas downloads as a PDF, which a browser can't make. */
export function downloadWords(file: { kind?: string } | null | undefined): string | null {
  if (!isCanvas(file)) return "Download";
  return window.atlas.canvases.savePdf ? "Download PDF" : null;
}

/** Where the copy is once it is in Downloads; null when it isn't. */
export async function downloadFile(
  sources: AtlasSources,
  file: {
    id: string;
    name: string;
    kind?: string;
    driveFile?: DriveFileView | null;
    drive?: { file: DriveFileView } | null;
  },
): Promise<string | null> {
  if (isCanvas(file)) return downloadCanvas(sources, file.id);
  if (file.kind === "doc") return downloadDoc(sources, file.id);
  const got = await sources.fileDownload(file.id).catch(() => null);
  const saved = got
    ? await window.atlas.files.saveToDownloads(got.name || file.name, got.bytes).catch(() => null)
    : null;
  const driveFile = file.drive?.file ?? file.driveFile;
  toast(saved && got ? savedWords(got, driveFile) : "Atlas couldn't save it to Downloads.");
  return saved;
}

async function downloadCanvas(sources: AtlasSources, fileId: string): Promise<string | null> {
  const canvas = await sources.canvas(fileId).catch(() => null);
  const saved =
    canvas &&
    (await (
      window.atlas.canvases.savePdf?.({
        fileId: canvas.file_id,
        module: canvas.module,
        theme: appTheme(),
        title: canvas.title,
        sources: sourcesForFrame(canvas.sources ?? []),
        pictures: await picturesOf(sources, canvas),
      }) ?? Promise.resolve(null)
    ).catch(() => null));
  toast(saved ? "Saved to Downloads as a PDF." : "Atlas couldn't save it to Downloads.");
  return saved;
}

async function downloadDoc(sources: AtlasSources, fileId: string): Promise<string | null> {
  const doc = await sources.doc(fileId).catch(() => null);
  const saved =
    doc &&
    (await window.atlas.files
      .saveToDownloads(`${doc.title}.md`, new TextEncoder().encode(doc.body))
      .catch(() => null));
  toast(saved ? "Saved to Downloads." : "Atlas couldn't save it to Downloads.");
  return saved;
}

async function picturesOf(
  sources: AtlasSources,
  canvas: CanvasView,
): Promise<Record<string, string>> {
  const read = await Promise.all(
    (canvas.images ?? []).map(async ({ name }) => {
      const got = await sources.canvasImage(canvas.canvas_id, name).catch(() => null);
      return got?.data && got.media_type
        ? [[name, `data:${got.media_type};base64,${got.data}`] as const]
        : [];
    }),
  );
  return Object.fromEntries(read.flat());
}

function savedWords(got: Downloaded, driveFile?: DriveFileView | null): string {
  const drive = DRIVE[driveFile?.provider ?? "google"];
  if (got.drive === "stale")
    return "Saved to Downloads. It's the version Atlas made, which may be out of date.";
  if (got.drive === "removed")
    return `Saved to Downloads. It's the version Atlas made: the file was removed from your ${drive}.`;
  return "Saved to Downloads.";
}
