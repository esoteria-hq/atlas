// A file on the rep's Mac shown in the side pane like a file Atlas made: its id is `mac:` and its
// path. On the desktop its bytes come from this Mac's main (`window.atlas.mac.readFile`); at the
// website, which has no Mac of its own, from the Mac that has it through the engine
// (`mac_file.read`, a chunk at a time over its device line). Only what the pane can draw on its
// own previews: a PDF's pages, a picture, a video, a recording, words.
import { MESSAGE_FILES } from "../../contract/generated";
import type { MacFileBytes, MacFileHere } from "../../preload/bridge";
import { kindOf } from "../../shared/mac-file-kinds";
import type { EngineClient } from "../../shared/engine-client";
import type { AtlasSources } from "./sources";
import type { OpenFile } from "./files";

/** Where the window reads a file on the rep's Mac. */
export interface MacFiles {
  /** It, when a Mac Atlas may reach has it; null otherwise. */
  file(path: string): Promise<MacFileHere | null>;
  /** Its bytes, when it is small enough to show here; null otherwise. */
  read(path: string): Promise<MacFileBytes | null>;
  /** Whether it is on this computer, so it opens in its own app and shows in Finder. */
  here: boolean;
}

/** The most the window takes of a Mac file (main's `MOST_PREVIEWED`). */
export const MOST_PREVIEWED = 25 * 1024 * 1024;

/** This Mac, through its main. */
export const onThisMac: MacFiles = {
  file: (path) => window.atlas.mac.file(path),
  read: (path) => window.atlas.mac.readFile(path),
  here: true,
};

/** The rep's Mac through the engine, for the website: the Mac that has it reads it. */
export function throughAtlas(engine: EngineClient): MacFiles {
  const first = (path: string) => engine.request("mac_file.read", { path, offset: 0 });
  return {
    here: false,
    file: async (path) => {
      try {
        const found = await first(path);
        return {
          path,
          name: found.name,
          folder: found.folder,
          kind: kindOf(found.name, false),
          size: found.size,
        };
      } catch {
        return null;
      }
    },
    read: async (path) => {
      try {
        let chunk = await first(path);
        if (chunk.size > MOST_PREVIEWED) return null;
        const data = new Uint8Array(chunk.size);
        let at = 0;
        for (;;) {
          const bytes = Uint8Array.from(atob(chunk.data), (c) => c.charCodeAt(0));
          data.set(bytes.subarray(0, data.length - at), at);
          at += bytes.length;
          if (chunk.end || at >= chunk.size) break;
          chunk = await engine.request("mac_file.read", {
            path,
            offset: at,
            fingerprint: chunk.fingerprint,
            device_id: chunk.device_id,
          });
        }
        return { name: chunk.name, size: chunk.size, data };
      } catch {
        return null;
      }
    },
  };
}

const PREFIX = "mac:";

/** The pane's id for the Mac file at `path`. */
export const macFileId = (path: string): string => PREFIX + path;

/** The path of a Mac file's pane id; null for a file Atlas made. */
export const macPathOf = (id: string): string | null =>
  id.startsWith(PREFIX) ? id.slice(PREFIX.length) : null;
const pathOf = macPathOf;

type Previewed = { kind: OpenFile["kind"]; mediaType: string };

const text = (mediaType: string): Previewed => ({ kind: "text", mediaType });
const audio = (mediaType: string): Previewed => ({ kind: "audio", mediaType });
// A code file's endings, as the engine reads code (`MESSAGE_FILES`, generated).
const CODE = Object.keys(MESSAGE_FILES.kinds.find((each) => each.word === "Code")?.endings ?? {});

const BY_EXTENSION: Readonly<Record<string, Previewed>> = {
  ...Object.fromEntries(CODE.map((ending) => [ending.slice(1), text("text/plain")])),
  yaml: text("application/yaml"),
  yml: text("application/yaml"),
  xml: text("application/xml"),
  html: text("text/html"),
  htm: text("text/html"),
  pdf: { kind: "pdf", mediaType: "application/pdf" },
  png: { kind: "image", mediaType: "image/png" },
  jpg: { kind: "image", mediaType: "image/jpeg" },
  jpeg: { kind: "image", mediaType: "image/jpeg" },
  gif: { kind: "image", mediaType: "image/gif" },
  webp: { kind: "image", mediaType: "image/webp" },
  bmp: { kind: "image", mediaType: "image/bmp" },
  mp4: { kind: "video", mediaType: "video/mp4" },
  m4v: { kind: "video", mediaType: "video/mp4" },
  mov: { kind: "video", mediaType: "video/quicktime" },
  // A video player plays a WebM recording's sound too.
  webm: { kind: "video", mediaType: "video/webm" },
  mp3: audio("audio/mpeg"),
  m4a: audio("audio/mp4"),
  wav: audio("audio/wav"),
  aac: audio("audio/aac"),
  ogg: audio("audio/ogg"),
  oga: audio("audio/ogg"),
  opus: audio("audio/opus"),
  flac: audio("audio/flac"),
  md: { kind: "markdown", mediaType: "text/markdown" },
  markdown: { kind: "markdown", mediaType: "text/markdown" },
  txt: { kind: "text", mediaType: "text/plain" },
  csv: { kind: "text", mediaType: "text/csv" },
  tsv: { kind: "text", mediaType: "text/tab-separated-values" },
  json: { kind: "text", mediaType: "application/json" },
  log: { kind: "text", mediaType: "text/plain" },
};

/** How the pane draws a file named `name` from its bytes alone (a file on the rep's Mac, one the
 * rep sent), or null when it can't (an Office file opens in its own app instead). */
export function previewOf(name: string): Previewed | null {
  const dot = name.lastIndexOf(".");
  return dot < 0 ? null : (BY_EXTENSION[name.slice(dot + 1).toLowerCase()] ?? null);
}

/** `sources` with every `mac:` id read from `mac`. */
/** The file reads a `mac:` id routes. */
type MacRoutes = Pick<AtlasSources, "file" | "fileBytes" | "fileDownload" | "filePdf" | "fileText">;

export function withMacFiles<S extends MacRoutes>(
  sources: S,
  mac: MacFiles = onThisMac,
): S & Pick<AtlasSources, "macFiles"> {
  const read = async (path: string): Promise<Uint8Array> => {
    const file = await mac.read(path);
    if (!file) throw new Error("This file isn't on your Mac, or it's too big to show here.");
    return file.data;
  };
  return {
    ...sources,
    macFiles: mac,
    file: async (id) => {
      const path = pathOf(id);
      if (path === null) return sources.file(id);
      const file = await mac.read(path);
      const shown = file && previewOf(file.name);
      if (!file || !shown) return null;
      return {
        id,
        name: file.name,
        kind: shown.kind,
        mediaType: shown.mediaType,
        bytes: file.size,
        at: new Date().toISOString(),
      };
    },
    fileBytes: (id) => {
      const path = pathOf(id);
      return path === null ? sources.fileBytes(id) : read(path);
    },
    fileDownload: async (id) => {
      const path = pathOf(id);
      return path === null ? sources.fileDownload(id) : { bytes: await read(path) };
    },
    filePdf: (id) => {
      const path = pathOf(id);
      return path === null ? sources.filePdf(id) : read(path).then((pdf) => ({ pdf }));
    },
    fileText: async (id) => {
      const path = pathOf(id);
      if (path === null) return sources.fileText(id);
      return { text: new TextDecoder().decode(await read(path)), truncated: false };
    },
  };
}
