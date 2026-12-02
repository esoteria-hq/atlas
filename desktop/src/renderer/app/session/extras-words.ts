// A message's files in words and limits (old Atlas apps/desktop/src/renderer/lib/attachments.ts
// `selectionError`, `formatSize`, `filesFromClipboard`, `dragHasFiles`): what they may be, from
// the engine's own table (`MESSAGE_FILES`, generated from `atlas/store/message_files.py`), and a
// file's size.
import { MESSAGE_FILES } from "../../../contract/generated";

/** A kind of file Atlas knows: its word, each of its endings with the media type the engine keeps
 * a file with it as, and the most a file of it may be. */
interface Kind {
  word: string;
  endings: Readonly<Record<string, string>>;
  mostBytes: number;
}

/** The kinds Atlas knows: pictures, PDF, Word, Excel, PowerPoint, CSV, text, data, web pages, code,
 * notebooks, email files, audio and video. Any other file goes too, under `MAX_FILE_BYTES`. */
const KINDS: readonly Kind[] = MESSAGE_FILES.kinds;

export const MAX_FILES = MESSAGE_FILES.perMessage;
const MB = 1024 * 1024;
export const MAX_FILE_BYTES = MESSAGE_FILES.mostBytes;
const mostOf = (word: string) =>
  KINDS.find((each) => each.word === word)?.mostBytes ?? MAX_FILE_BYTES;

/** Which files Atlas takes and how big, as the + key's hint and the drop area say it. */
export const WHAT_ATLAS_TAKES =
  `Any file. Up to ${MAX_FILES} a message, ${mostOf("Picture") / MB} MB a picture,` +
  ` ${mostOf("Audio") / MB} MB audio, ${mostOf("Video") / MB} MB video,` +
  ` ${MAX_FILE_BYTES / MB} MB anything else.`;

/** The pictures the app draws. An iPhone's HEIC or HEIF and a TIFF it can't, so those show as
 * files; the model sees each as the JPEG the engine makes of it. */
const DRAWN = new Set(["image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"]);

/** A file of this media type shows as itself, a picture. */
export const drawsPicture = (mediaType: string): boolean => DRAWN.has(mediaType);

const endingOf = (name: string) => {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
};

/** A file's kind, by its ending first, then its media type (a computer may name a file's type
 * wrongly: TypeScript as video); undefined for a kind Atlas doesn't know. */
const kindOf = (f: Pick<File, "name" | "type">): Kind | undefined => {
  const ending = endingOf(f.name);
  return (
    KINDS.find((each) => Object.hasOwn(each.endings, ending)) ??
    KINDS.find((each) => Object.values(each.endings).includes(f.type))
  );
};

/** The most a file may be: its kind's (25 MB a picture, 200 MB audio, 500 MB video), else 250 MB. */
export const mostBytesOf = (f: Pick<File, "name" | "type">): number =>
  kindOf(f)?.mostBytes ?? MAX_FILE_BYTES;

/** "12 KB", "15.0 MB". */
export function sizeOf(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Why a message's files can't all go, or null when they fit. */
export function filesRefusal(
  files: readonly Pick<File, "name" | "size" | "type">[],
): string | null {
  if (files.length > MAX_FILES) return `too many files. Up to ${MAX_FILES} per message`;
  for (const f of files) {
    const most = mostBytesOf(f);
    if (f.size > most)
      return `"${f.name}" is ${sizeOf(f.size)}. The per-file limit is ${sizeOf(most)}`;
  }
  return null;
}

/** The files in a paste: a screenshot, an image off a page, a file copied in Finder. A paste of
 * words has none, and stays the field's. */
export function pastedFiles(items: DataTransferItemList | null | undefined): File[] {
  return Array.from(items ?? [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter((f): f is File => f !== null);
}

/** A drag carries files, not a selection or a link. */
export const dragHasFiles = (data: DataTransfer | null | undefined) =>
  Array.from(data?.types ?? []).includes("Files");
