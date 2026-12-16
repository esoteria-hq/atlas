// A message's files in words and limits, from the engine's own table (`MESSAGE_FILES`).
// Ported from old Atlas apps/desktop/src/renderer/lib/attachments.ts.
import { MESSAGE_FILES } from "../../contract/generated";

interface Kind {
  word: string;
  endings: Readonly<Record<string, string>>;
  mostBytes: number;
}

const KINDS: readonly Kind[] = MESSAGE_FILES.kinds;

const MAX_FILES = MESSAGE_FILES.perMessage;
const MB = 1024 * 1024;
const MAX_FILE_BYTES = MESSAGE_FILES.mostBytes;
const mostOf = (word: string) =>
  KINDS.find((each) => each.word === word)?.mostBytes ?? MAX_FILE_BYTES;

export const WHAT_ATLAS_TAKES =
  `Any file. Up to ${MAX_FILES} a message, ${mostOf("Picture") / MB} MB a picture,` +
  ` ${mostOf("Audio") / MB} MB audio, ${mostOf("Video") / MB} MB video,` +
  ` ${MAX_FILE_BYTES / MB} MB anything else.`;

/** Pictures the browser draws natively; HEIC/HEIF also get staged photo previews. */
const DRAWN = new Set(["image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp"]);
const HEIC_TYPES = new Set([
  "image/heic",
  "image/heif",
  "image/heic-sequence",
  "image/heif-sequence",
]);
const HEIC_ENDINGS = new Set([".heic", ".heif"]);

export const drawsPicture = (mediaType: string): boolean => DRAWN.has(mediaType);

const endingOf = (name: string) => {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot).toLowerCase() : "";
};

export const isHeicFile = (file: Pick<File, "name" | "type">): boolean =>
  HEIC_TYPES.has(file.type.toLowerCase()) || HEIC_ENDINGS.has(endingOf(file.name));

export const isPictureAttachment = (file: Pick<File, "name" | "type">): boolean =>
  drawsPicture(file.type) || isHeicFile(file);

/** By ending first: a computer may name a file's type wrongly (TypeScript as video). */
const kindOf = (f: Pick<File, "name" | "type">): Kind | undefined => {
  const ending = endingOf(f.name);
  return (
    KINDS.find((each) => Object.hasOwn(each.endings, ending)) ??
    KINDS.find((each) => Object.values(each.endings).includes(f.type))
  );
};

export const mostBytesOf = (f: Pick<File, "name" | "type">): number =>
  kindOf(f)?.mostBytes ?? MAX_FILE_BYTES;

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

/** The files in a paste; a paste of words has none, and stays the field's. */
export function pastedFiles(items: DataTransferItemList | null | undefined): File[] {
  return Array.from(items ?? [])
    .filter((item) => item.kind === "file")
    .map((item) => item.getAsFile())
    .filter((f): f is File => f !== null);
}

export const dragHasFiles = (data: DataTransfer | null | undefined) =>
  Array.from(data?.types ?? []).includes("Files");
