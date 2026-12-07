// What a file is, in words: its kind by its name, its size, and who it was for.
import type { OpenFile } from "../../api/files";

const WORD: Record<string, string> = {
  pdf: "PDF",
  xlsx: "Spreadsheet",
  xls: "Spreadsheet",
  csv: "Spreadsheet",
  pptx: "Deck",
  docx: "Document",
  doc: "Document",
  md: "Text",
  txt: "Text",
  png: "Image",
  jpg: "Image",
  jpeg: "Image",
  gif: "Image",
  webp: "Image",
  svg: "Image",
  mp3: "Audio",
  wav: "Audio",
  m4a: "Audio",
  aac: "Audio",
  ogg: "Audio",
  oga: "Audio",
  opus: "Audio",
  flac: "Audio",
  mp4: "Video",
  mov: "Video",
  zip: "Archive",
  html: "Page",
};

export const fileWord = (name: string): string =>
  /\.canvas\.tsx$/i.test(name)
    ? "Canvas"
    : /\.doc\.md$/i.test(name)
      ? "Doc"
      : (WORD[name.toLowerCase().split(".").pop() ?? ""] ?? "File");

export function fileHead(file: OpenFile): string {
  const made = file.madeBy;
  const by = !made ? null : "askSession" in made ? "from your chat" : `from ${made.routine}`;
  return [fileWord(file.name), by].filter(Boolean).join(" · ");
}

export function sizeOf(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
