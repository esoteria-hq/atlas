// The files Atlas makes: what a file is, its preview, its words and bytes, and placing it in the
// user's
// Drive (ported from old Atlas apps/desktop/src/renderer/lib/files.ts).
import {
  type ArtifactVerification,
  type DriveFileView,
  type DriveState,
  RPC_ERROR_CODES,
} from "../../contract/generated";
import { EngineError } from "../../shared/engine-client";
import { useQuery } from "@tanstack/react-query";
import { type AtlasSources, useSources } from "./sources";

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

/** A file's read, shared by its preview and what reads it ahead. */
export const fileQuery = (sources: AtlasSources, id: string) => ({
  queryKey: ["file", id],
  queryFn: () => sources.file(id),
});

export function useFile(id: string | null) {
  const sources = useSources();
  return useQuery({ ...fileQuery(sources, id ?? ""), enabled: id !== null });
}

export const PREVIEW_READ = { refetchOnWindowFocus: false, gcTime: 30_000 } as const;

const stillDrawing = (error: unknown) =>
  error instanceof EngineError && error.code === RPC_ERROR_CODES.UNAVAILABLE;

/** The PDF a file's preview draws, waiting while the engine draws its pages (each ask waits up to
 * 25 seconds there). */
export function useFilePdf(id: string) {
  const sources = useSources();
  return useQuery({
    queryKey: ["file-pdf", id],
    queryFn: () => sources.filePdf(id),
    retry: (failures, error) => stillDrawing(error) && failures < 8,
    retryDelay: 1000,
    ...PREVIEW_READ,
  });
}

/** A spreadsheet's sheets for the grid; an error means the preview falls back to PDF pages. */
export function useFileSheets(id: string) {
  const sources = useSources();
  return useQuery({
    queryKey: ["file-sheets", id],
    queryFn: () => sources.fileSheets(id),
    retry: false,
    ...PREVIEW_READ,
  });
}

/** A file's words, when `id` names one. */
export function useFileText(id: string | null) {
  const sources = useSources();
  return useQuery({
    queryKey: ["file-text", id],
    queryFn: () => sources.fileText(id ?? ""),
    enabled: id !== null,
    ...PREVIEW_READ,
  });
}
