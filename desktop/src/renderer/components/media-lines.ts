// The files an answer names on MEDIA: lines (Hermes's delivery), split out of its words: a whole
// line beginning `MEDIA:`, outside a code fence of backticks or tildes, names one file on the
// cloud computer, in the one spelling a published file records (atlas/store/published_files.py).
import { normalPath } from "../lib/cloud-path";
import { type Fence, fenceAfter } from "../lib/fences";

const PREFIX = "MEDIA:";

/** An answer in order: runs of words, and runs of files named on consecutive MEDIA: lines. */
export type ReplySegment = { kind: "words"; text: string } | { kind: "files"; paths: string[] };

/** `text` as words and file runs. While `streaming`, a last line that is or may become a MEDIA:
 * line waits until it is whole. */
export function splitMedia(text: string, streaming = false): ReplySegment[] {
  const segments: ReplySegment[] = [];
  const lines = text.split("\n");
  let words: string[] = [];
  let fence: Fence | null = null;
  const flush = () => {
    const joined = words.join("\n");
    if (joined.trim()) segments.push({ kind: "words", text: joined });
    words = [];
  };
  lines.forEach((line, index) => {
    const unfinished = streaming && index === lines.length - 1;
    let isFence: boolean;
    [fence, isFence] = fenceAfter(fence, line);
    const media = !isFence && fence === null && line.startsWith(PREFIX);
    if (unfinished && fence === null && line && (media || PREFIX.startsWith(line))) return;
    const path = media ? normalPath(line.slice(PREFIX.length)) : "";
    if (!path) {
      words.push(line);
      return;
    }
    flush();
    const previous = segments.at(-1);
    if (previous?.kind === "files") previous.paths.push(path);
    else segments.push({ kind: "files", paths: [path] });
  });
  flush();
  return segments;
}

/** The paths an answer names, once each. */
export const mediaPaths = (text: string): string[] => [
  ...new Set(splitMedia(text).flatMap((s) => (s.kind === "files" ? s.paths : []))),
];

/** An answer's words without its MEDIA: lines, for Copy, Tab and pages that show no cards. */
export const withoutMedia = (text: string): string =>
  splitMedia(text)
    .flatMap((s) => (s.kind === "words" ? [s.text.replace(/^\n+|\n+$/g, "")] : []))
    .join("\n\n");
