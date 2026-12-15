// Closes what a streaming reply has opened but not yet closed, so its markdown reads as it will
// once done.
import { type Fence, fenceAfter } from "../lib/fences";

const MARKERS = ["**", "~~", "*"] as const;
type Marker = (typeof MARKERS)[number];
const MATH_FENCE = /^ {0,3}(\${2,})[ \t]*$/;

/** `text` with what it leaves open closed; finished markdown comes back unchanged. A marker
 * nothing follows yet is dropped, and a link shows its words until its address has arrived. */
export function repairStreaming(text: string): string {
  const { open, after } = fences(text);
  if (open) return text.endsWith("\n") ? `${text}${open}` : `${text}\n${open}`;
  return text.slice(0, after) + repairProse(text.slice(after));
}

function fences(text: string): { open: string | null; after: number } {
  let openFence: Fence | null = null;
  let openMath: string | null = null;
  let after = 0;
  let at = 0;
  for (const line of text.split("\n")) {
    if (openMath) {
      const match = MATH_FENCE.exec(line);
      if (match && (match[1]?.length ?? 0) >= openMath.length) {
        openMath = null;
        after = Math.min(text.length, at + line.length + 1);
      }
      at += line.length + 1;
      continue;
    }

    const wasOpen = openFence;
    let isFence: boolean;
    [openFence, isFence] = fenceAfter(openFence, line);
    if (isFence && wasOpen) after = Math.min(text.length, at + line.length + 1);
    else if (!openFence && !isFence) {
      const match = MATH_FENCE.exec(line);
      if (match?.[1]) openMath = match[1];
    }
    at += line.length + 1;
  }
  return { open: openFence?.run ?? openMath, after };
}

function repairProse(prose: string): string {
  const initial = scan(prose);
  if (initial.openMath) {
    const { run, at } = initial.openMath;
    if (prose.slice(at + run.length).trim() === "") return prose.slice(0, at);
    return `${prose.trimEnd()}${run}`;
  }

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

function scan(text: string): {
  open: Map<Marker, number>;
  inCode: boolean;
  openMath: { run: string; at: number } | null;
} {
  const open = new Map<Marker, number>();
  let inCode = false;
  let openMath: { run: string; at: number } | null = null;
  let i = 0;
  while (i < text.length) {
    if (!inCode && text[i] === "\\" && i + 1 < text.length) {
      i += 2;
      continue;
    }
    if (!openMath && text[i] === "`") {
      inCode = !inCode;
      i += 1;
      continue;
    }
    if (!inCode && text[i] === "$") {
      let end = i;
      while (end < text.length && text[end] === "$") end += 1;
      const len = end - i;
      if (openMath) {
        if (len === openMath.run.length) openMath = null;
        i = end;
        continue;
      }
      if (len >= 2) {
        openMath = { run: text.slice(i, end), at: i };
        i = end;
        continue;
      }
      i = end;
      continue;
    }
    if (inCode || openMath) {
      i += 1;
      continue;
    }
    const marker = MARKERS.find((m) => text.startsWith(m, i));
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
  return { open, inCode, openMath };
}

function isBullet(text: string, at: number): boolean {
  const lineStart = text.lastIndexOf("\n", at - 1) + 1;
  return text.slice(lineStart, at).trim() === "" && text[at + 1] === " ";
}
