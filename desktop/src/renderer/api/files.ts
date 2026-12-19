// The files Atlas makes: what a file is, its preview, its words and bytes, and placing it in the
// user's
// Drive (ported from old Atlas apps/desktop/src/renderer/lib/files.ts).
import {
  type ArtifactVerification,
  type CanvasDiffResult,
  type CanvasFeedbackRating,
  type CanvasFeedbackResult,
  type CanvasImageResult,
  type CanvasRefreshResult,
  type CanvasVersionsResult,
  type CanvasView,
  type DocDiffResult,
  type DocSaveResult,
  type DocVersionsResult,
  type DocView,
  type DriveFileView,
  type DriveState,
  RPC_ERROR_CODES,
  type ShareListResult,
  type ShareView,
} from "../../contract/generated";
import { EngineError } from "../../shared/engine-client";
import { useQuery } from "@tanstack/react-query";
import type { MacFiles } from "./mac-file-sources";
import { useFilesApi } from "./published-files";
import type { SessionFiles } from "./session-files";

/** A file's Drive file and whether Atlas last found it removed from the user's drive. */
interface OpenFileDrive {
  file: DriveFileView;
  removed: boolean;
}

/** Preview hints for files read directly rather than from a retained PDF/image copy. */
interface OpenFilePreview {
  /** Atlas has no PDF copy of it (a file the user sent, a card file): a workbook whose sheets the
   * engine can't read shows its words instead. */
  noPdfCopy?: boolean;
  /** The pane draws it from the engine's copy of it (`filePicture`): a picture Chromium can't
   * draw from its bytes, an iPhone's HEIC or HEIF, a TIFF. Download still saves its bytes. */
  preparedPicture?: boolean;
}

/** Format, size, retention, verification, and preview metadata for an open file. */
interface OpenFileMeta {
  mediaType?: string;
  bytes?: number;
  retained?: boolean;
  verification?: ArtifactVerification | null;
  preview?: OpenFilePreview;
}

export interface OpenFile {
  id: string;
  name: string;
  /** What its preview draws: its pages, an Office file's PDF, its words, a picture, a player
   * (video, or a recording), or nothing. */
  kind:
    | "pdf"
    | "office"
    | "text"
    | "markdown"
    | "image"
    | "video"
    | "audio"
    | "canvas"
    | "doc"
    | "other";
  /** When Atlas made it (ISO). */
  at: string;
  meta: OpenFileMeta;
  /** For an ask the user made (the session it was asked in), or by a routine (its name). */
  madeBy?: { askSession: string } | { routine: string };
  /** Its Drive file, the user's own in their Atlas folder, when it was placed as one: its keys open
   * it there instead of Save to Drive. */
  drive?: OpenFileDrive | null;
}

/** A file as Download saves it: its bytes, the name it saves as when not the file's own (a Google
 * file's export: `territory.xls` comes as `territory.xlsx`), and how its Drive file was read. */
export interface Downloaded {
  bytes: Uint8Array;
  name?: string | null;
  drive?: DriveState | null;
}

export interface DrivePlace {
  provider: "google" | "microsoft";
  url: string;
}

/** A text file's words as its preview reads them, cut short (`truncated`) past what the engine
 * reads of one. */
export interface FileWords {
  text: string;
  truncated: boolean;
}

/** A picture as the pane draws it: its bytes and their media type. */
export interface DrawnPicture {
  mediaType: string;
  bytes: Uint8Array;
}

/** One sheet of a spreadsheet as its cells show, cut short (`truncated`) past the grid's size. */
export interface Sheet {
  name: string;
  rows: string[][];
  truncated: boolean;
}

/**
 * A preview's read of a file with its Drive file's `drive` state: as it is now in the user's Drive,
 * Atlas's version while the Drive is unreachable (`stale`), or `removed`; none with no Drive file.
 * */
export interface SheetsRead {
  sheets: Sheet[];
  drive?: DriveState | null;
}

export interface PdfRead {
  pdf: Uint8Array;
  drive?: DriveState | null;
}

/** Why a file couldn't be placed in the user's Drive. */
export type DriveRefusal = "no_drive" | "file_missing" | "place_failed";

export interface FilesApi {
  /** A file Atlas made; null when it isn't kept any more. */
  file(id: string): Promise<OpenFile | null>;
  deleteFile?: (id: string) => Promise<void>;
  /** The PDF a file's preview draws: the file, or the view-only PDF Atlas makes of an Office file
   * (a Drive file's pages as it is now). */
  filePdf(id: string): Promise<PdfRead>;
  /** A text or markdown file's words. */
  fileText(id: string): Promise<FileWords>;
  /** A spreadsheet's sheets as their cells show (a Drive file's as it is now); rejects for a file
   * it can't read. */
  fileSheets(id: string): Promise<SheetsRead>;
  /** The file itself, to show or play. */
  fileBytes(id: string): Promise<Uint8Array>;
  /** The Canvas a Canvas's file card names, at its newest or a requested version; null when it
   * isn't kept. */
  canvas(fileId: string, version?: number): Promise<CanvasView | null>;
  /** Saved compiled versions of a Canvas, oldest first. */
  canvasVersions(fileId: string): Promise<CanvasVersionsResult>;
  /** Unified diff between two compiled versions of a Canvas. */
  canvasDiff(fileId: string, fromVersion: number, toVersion: number): Promise<CanvasDiffResult>;
  /** Reads the Canvas's connector sources with the user's connections (at most every 2 s; the
   * engine answers the kept values sooner) and answers every source's value. */
  refreshCanvas(fileId: string): Promise<CanvasRefreshResult>;
  /** Records consent for the Canvas's live connector sources and reads them right away. */
  allowCanvasLive(fileId: string): Promise<CanvasRefreshResult>;
  /** Records or clears Good/Bad page feedback for the Canvas's current version. */
  setCanvasFeedback(
    fileId: string,
    rating: CanvasFeedbackRating | null,
  ): Promise<CanvasFeedbackResult>;
  /** One picture a Canvas holds, as base64; null fields when it holds none of that name. */
  canvasImage(canvasId: string, name: string): Promise<CanvasImageResult>;
  /** The Doc a Doc's file card names, at its newest or a requested version; null when it isn't
   * kept. */
  doc(fileId: string, version?: number): Promise<DocView | null>;
  /** Saved versions of a Doc, oldest first. */
  docVersions(fileId: string): Promise<DocVersionsResult>;
  /** Unified diff between two saved versions of a Doc. */
  docDiff(fileId: string, fromVersion: number, toVersion: number): Promise<DocDiffResult>;
  /** Saves the user's edit as the Doc's next version, made from `version`; refused (with the
   * Doc as it is) when it changed since. */
  saveDoc(fileId: string, body: string, version: number): Promise<DocSaveResult>;
  /** A file's (or Canvas's, by any of its files) shares open now, the newest first, and whether
   * anyone else can reach Atlas to open one. */
  shares(fileId: string): Promise<ShareListResult>;
  /** Shares it with named people, or as a link that ends in `days`; rejects with why not. */
  share(fileId: string, how: { people: string[] } | { days: number }): Promise<ShareView>;
  /** Stops a share at once. */
  revokeShare(id: string): Promise<void>;
  /** The file as Download saves it: a Drive file as the Office file it is now, its name and how it
   * was read. */
  fileDownload(id: string): Promise<Downloaded>;
  /** The engine's copy of a picture the pane can't draw from its bytes (`OpenFile.preparedPicture`:
   * a JPEG, or a PNG with transparency); absent where no file is drawn so. */
  filePicture?: (id: string) => Promise<DrawnPicture>;
  /** Places the file in the user's Drive or OneDrive; rejects with a `DriveRefusal` message. */
  saveFileToDrive(id: string): Promise<DrivePlace>;
  /** The files published for a session, newest first, and the old Projects' moved folders. */
  sessionFiles(sessionId: string): Promise<SessionFiles>;
  /** Where the window reads a file on the user's Mac: this Mac, or at the website the Mac that has
   * it, through the engine. */
  macFiles: MacFiles;
}

/** A file's read, shared by its preview and what reads it ahead. */
export const fileQuery = (sources: Pick<FilesApi, "file">, id: string) => ({
  queryKey: ["file", id],
  queryFn: () => sources.file(id),
});

export function useFile(id: string | null) {
  const files = useFilesApi();
  return useQuery({ ...fileQuery(files, id ?? ""), enabled: id !== null });
}

export const PREVIEW_READ = { refetchOnWindowFocus: false, gcTime: 30_000 } as const;

const stillDrawing = (error: unknown) =>
  error instanceof EngineError && error.code === RPC_ERROR_CODES.UNAVAILABLE;

/** The PDF a file's preview draws, waiting while the engine draws its pages (each ask waits up to
 * 25 seconds there). */
export function useFilePdf(id: string) {
  const files = useFilesApi();
  return useQuery({
    queryKey: ["file-pdf", id],
    queryFn: () => files.filePdf(id),
    retry: (failures, error) => stillDrawing(error) && failures < 8,
    retryDelay: 1000,
    ...PREVIEW_READ,
  });
}

/** A spreadsheet's sheets for the grid; an error means the preview falls back to PDF pages. */
export function useFileSheets(id: string) {
  const files = useFilesApi();
  return useQuery({
    queryKey: ["file-sheets", id],
    queryFn: () => files.fileSheets(id),
    retry: false,
    ...PREVIEW_READ,
  });
}

/** A file's words, when `id` names one. */
export function useFileText(id: string | null) {
  const files = useFilesApi();
  return useQuery({
    queryKey: ["file-text", id],
    queryFn: () => files.fileText(id ?? ""),
    enabled: id !== null,
    ...PREVIEW_READ,
  });
}
