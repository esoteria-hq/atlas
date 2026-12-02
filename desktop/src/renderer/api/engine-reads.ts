// The files the side pane can't draw from their bytes that the engine reads for it instead: a Word
// or PowerPoint file, a notebook or an email file as its words, a workbook as its sheet grid, and
// a picture Chromium can't draw (an iPhone's HEIC or HEIF, a TIFF) as the engine draws it. A file
// the rep sent (`sent-file-sources.ts`) and a card file (`card-file-sources.ts`) open so, each
// kind giving `withEngineFiles` its pane ids and its engine requests; a file on the Mac never goes
// to the engine to be shown, so it opens in its own app.
import type {
  ArtifactSheetsResult,
  ArtifactTextResult,
  FilePictureResult,
} from "../../contract/generated";
import type { DrawnPicture, OpenFile } from "./files";
import { previewOf } from "./mac-file-sources";
import type { AtlasSources } from "./sources";

type Shown = { kind: OpenFile["kind"]; mediaType: string; preparedPicture?: boolean };

const prepared = (mediaType: string): Shown => ({
  kind: "image",
  mediaType,
  preparedPicture: true,
});

// Word, PowerPoint and a notebook come back as markdown (headings, lists and fenced code kept), a
// document page; an email file's header and words keep their lines; a workbook is an Office file,
// whose preview is its sheet grid; a HEIC, HEIF or TIFF is the JPEG (PNG with transparency) the
// model sees.
const BY_EXTENSION: Readonly<Record<string, Shown>> = {
  docx: {
    kind: "markdown",
    mediaType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  },
  pptx: {
    kind: "markdown",
    mediaType: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  },
  ipynb: { kind: "markdown", mediaType: "application/x-ipynb+json" },
  eml: { kind: "text", mediaType: "message/rfc822" },
  msg: { kind: "text", mediaType: "application/vnd.ms-outlook" },
  xlsx: {
    kind: "office",
    mediaType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  },
  xls: { kind: "office", mediaType: "application/vnd.ms-excel" },
  // Old Office files come back as their modern kind's markdown; the other formats people still
  // send as their words: an invite's events, a card's contacts, a zip's list of files.
  doc: { kind: "markdown", mediaType: "application/msword" },
  ppt: { kind: "markdown", mediaType: "application/vnd.ms-powerpoint" },
  rtf: { kind: "text", mediaType: "application/rtf" },
  odt: { kind: "text", mediaType: "application/vnd.oasis.opendocument.text" },
  odp: { kind: "text", mediaType: "application/vnd.oasis.opendocument.presentation" },
  ods: { kind: "text", mediaType: "application/vnd.oasis.opendocument.spreadsheet" },
  pages: { kind: "text", mediaType: "application/vnd.apple.pages" },
  numbers: { kind: "text", mediaType: "application/vnd.apple.numbers" },
  key: { kind: "text", mediaType: "application/vnd.apple.keynote" },
  zip: { kind: "text", mediaType: "application/zip" },
  ics: { kind: "text", mediaType: "text/calendar" },
  vcf: { kind: "text", mediaType: "text/vcard" },
  heic: prepared("image/heic"),
  heif: prepared("image/heif"),
  tif: prepared("image/tiff"),
  tiff: prepared("image/tiff"),
};

/** How the pane shows a file named `name` from the engine's words, sheets or drawing of it, or
 * null when the engine doesn't read it for the pane. */
export function engineReadOf(name: string): Shown | null {
  const dot = name.lastIndexOf(".");
  return dot < 0 ? null : (BY_EXTENSION[name.slice(dot + 1).toLowerCase()] ?? null);
}

/** How the pane shows a file the engine keeps: from its bytes when it can (`previewOf`), else from
 * the engine's reads of it; null when it can't show it at all. */
export const shownOf = (name: string): Shown | null => previewOf(name) ?? engineReadOf(name);

/** The engine's drawing of a picture (`message_file.picture`, `approval.card_file_picture`). */
export const drawnOf = (read: FilePictureResult): DrawnPicture => ({
  mediaType: read.media_type,
  bytes: Uint8Array.from(atob(read.data), (c) => c.charCodeAt(0)),
});

/** One kind of file the engine keeps, as the pane reaches it: the file a pane id names, and the
 * engine's reads of it. */
export interface EngineFiles<F extends { name: string }> {
  /** The file `id` names; null for any other kind's id. */
  of: (id: string) => F | null;
  /** Its size, when its id carries it. */
  size?: (file: F) => number;
  /** All of its bytes, as the engine keeps it. */
  bytes: (file: F) => Promise<Uint8Array>;
  text: (file: F) => Promise<ArtifactTextResult>;
  sheets: (file: F) => Promise<ArtifactSheetsResult>;
  picture: (file: F) => Promise<FilePictureResult>;
}

/** The file reads an engine file's id routes. */
export type EngineRoutes = Pick<
  AtlasSources,
  "file" | "fileBytes" | "fileDownload" | "filePicture" | "filePdf" | "fileText" | "fileSheets"
>;

/** `sources` with every id `files` names read from the engine, and any other id from `sources`. */
export function withEngineFiles<F extends { name: string }, S extends EngineRoutes>(
  files: EngineFiles<F>,
  sources: S,
): S & Pick<AtlasSources, "filePicture"> {
  const bytes = async (id: string): Promise<Uint8Array | null> => {
    const file = files.of(id);
    return file ? files.bytes(file) : null;
  };
  return {
    ...sources,
    file: async (id) => {
      const file = files.of(id);
      if (!file) return sources.file(id);
      const shown = shownOf(file.name);
      if (!shown) return null;
      const opened: OpenFile = {
        id,
        name: file.name,
        kind: shown.kind,
        mediaType: shown.mediaType,
        ...(files.size ? { bytes: files.size(file) } : {}),
        noPdfCopy: true,
        preparedPicture: shown.preparedPicture,
        at: new Date().toISOString(),
      };
      return opened;
    },
    fileBytes: async (id) => (await bytes(id)) ?? sources.fileBytes(id),
    fileDownload: async (id) => {
      const found = await bytes(id);
      return found ? { bytes: found } : sources.fileDownload(id);
    },
    filePicture: async (id) => {
      const file = files.of(id);
      if (file) return drawnOf(await files.picture(file));
      if (!sources.filePicture) throw new Error("Atlas draws no copy of this file.");
      return sources.filePicture(id);
    },
    filePdf: async (id) => {
      const pdf = await bytes(id);
      return pdf ? { pdf } : sources.filePdf(id);
    },
    fileText: async (id) => {
      const file = files.of(id);
      if (!file) return sources.fileText(id);
      if (engineReadOf(file.name)) {
        const { content, truncated } = await files.text(file);
        return { text: content, truncated };
      }
      return { text: new TextDecoder().decode(await files.bytes(file)), truncated: false };
    },
    fileSheets: async (id) => {
      const file = files.of(id);
      return file ? { sheets: (await files.sheets(file)).sheets } : sources.fileSheets(id);
    },
  };
}
