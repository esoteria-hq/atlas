// Closes what a streaming reply has opened but not yet closed (bold, italics, strikethrough,
// inline code, a code fence of backticks or tildes, a link), so its markdown reads while it
// streams as it will once done.
import { type Fence, fenceAfter } from "../lib/fences";

const MARKERS = ["**", "~~", "*"] as const;
type Marker = (typeof MARKERS)[number];

/** `text` with what it leaves open closed; finished markdown comes back unchanged. A marker
 * nothing follows yet is dropped, and a link shows its words until its address has arrived. */
export function repairStreaming(text: string): string {
  const { open, after } = fences(text);
  // Inside an open fence every word is code: close it with its own kind and repair nothing in it.
  if (open) return text.endsWith("\n") ? `${text}${open}` : `${text}\n${open}`;
  return text.slice(0, after) + repairProse(text.slice(after));
}

/** The fence still open at the end of `text` (as its run, which closes it), and where the prose
 * after the last closed fence begins. */
function fences(text: string): { open: string | null; after: number } {
  let open: Fence | null = null;
  let after = 0;
  let at = 0;
  for (const line of text.split("\n")) {
    const wasOpen = open;
    let isFence: boolean;
    [open, isFence] = fenceAfter(open, line);
    if (isFence && wasOpen) after = Math.min(text.length, at + line.length + 1);
    at += line.length + 1;
  }
  return { open: open?.run ?? null, after };
}

function repairProse(prose: string): string {
  const text = prose.replace(/\[([^\]\n]*)\]\([^)\s]*$/, "$1").replace(/\[([^\]\n]*)$/, "$1");
  const { open, inCode } = scan(text);
  if (inCode) return `${text.trimEnd()}\``;

  let repaired = text;
  const closers: Marker[] = [];
  for (const [marker, at] of [...open].sort((a, b) => b[1] - a[1])) {
    if (repaired.slice(at + marker.length).trim() === "") repaired = repaired.slice(0, at);
    else closers.push(marker);
  }
  return closers.length ? repaired.trimEnd() + closers.join("") : repaired;
}

/** The markers still open at the end of `text` and where each opened, outside inline code. */
function scan(text: string): { open: Map<Marker, number>; inCode: boolean } {
  const open = new Map<Marker, number>();
  let inCode = false;
  let i = 0;
  while (i < text.length) {
    if (text[i] === "`") {
      inCode = !inCode;
      i += 1;
      continue;
    }
    const marker = inCode ? undefined : MARKERS.find((m) => text.startsWith(m, i));
    if (!marker) {
      i += 1;
      continue;
    }
    if (marker === "*" && isBullet(text, i)) {
      i += 1;
      continue;
    }
    if (open.has(marker)) open.delete(marker);
    else open.set(marker, i);
    i += marker.length;
  }
  return { open, inCode };
}

/** A star that starts a list item: only spaces before it on its line, and a space after. */
function isBullet(text: string, at: number): boolean {
  const lineStart = text.lastIndexOf("\n", at - 1) + 1;
  return text.slice(lineStart, at).trim() === "" && text[at + 1] === " ";
}
