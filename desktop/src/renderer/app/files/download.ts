// A copy of one of the rep's files put in their Downloads (old Atlas apps/desktop/src/renderer/
// lib/result-download.ts): the file as Atlas gives it to download (a Drive file as the Office file
// it is now, under that file's name), saved by main, never over another file; one toast says how it
// went, and when it is the version Atlas made because the Drive file couldn't be read.
import type { CanvasView, DriveFileView } from "../../../contract/generated";
import { appTheme } from "../../lib/app-theme";
import type { Downloaded } from "../../api/files";
import type { AtlasSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { sourcesForFrame } from "./canvas-live";
import { DRIVE } from "./DriveFileKey";

/** Whether a file (an open one, a card's, the pane's) is a Canvas's version. */
export const isCanvas = (file: { kind?: string } | null | undefined): boolean =>
  file?.kind === "canvas";

/** The Download key's words for `file`, or null where it has none: a Canvas downloads as a PDF,
 * which the app makes and a browser can't (it can't print a sealed frame). */
export function downloadWords(file: { kind?: string } | null | undefined): string | null {
  if (!isCanvas(file)) return "Download";
  return window.atlas.canvases.savePdf ? "Download PDF" : null;
}

/** Where the copy is once it is in Downloads (`files.saveToDownloads`), null when it isn't. A
 * Canvas goes as a PDF of the version it shows now, a Doc as Markdown of its newest version, the
 * user's edits in it. */
export async function downloadFile(
  sources: AtlasSources,
  file: { id: string; name: string; kind?: string; driveFile?: DriveFileView | null },
): Promise<string | null> {
  if (isCanvas(file)) return downloadCanvas(sources, file.id);
  if (file.kind === "doc") return downloadDoc(sources, file.id);
  const got = await sources.fileDownload(file.id).catch(() => null);
  const saved = got
    ? await window.atlas.files.saveToDownloads(got.name || file.name, got.bytes).catch(() => null)
    : null;
  toast(saved && got ? savedWords(got, file.driveFile) : "Atlas couldn't save it to Downloads.");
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

/** The pictures a Canvas keeps, as `data:` addresses by name, for its PDF; one that won't come is
 * left out, its words showing in its place. */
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
