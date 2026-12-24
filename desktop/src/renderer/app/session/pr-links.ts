// Detection and splitting of standalone GitHub pull request URLs in chat messages.
import { type Fence, fenceAfter } from "../../lib/fences";

export interface PrUrlTarget {
  url: string;
  owner: string;
  repo: string;
  number: number;
}

type PrSplitSegment = { kind: "text"; text: string } | { kind: "pr"; target: PrUrlTarget };

const STANDALONE_PR_URL =
  /^https?:\/\/(?:www\.)?github\.com\/([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)\/pull\/(\d+)\/?(?:\?[^\s]*)?(?:#[^\s]*)?$/i;

/** Parses a trimmed line that is nothing but a GitHub pull request URL. */
export function parseStandalonePrUrl(line: string): PrUrlTarget | null {
  const trimmed = line.trim();
  if (!trimmed) return null;
  const match = STANDALONE_PR_URL.exec(trimmed);
  if (!match?.[1] || !match[2] || !match[3]) return null;
  const [, owner, repo, rawNumber] = match;
  if (owner === "." || owner === ".." || repo === "." || repo === "..") return null;
  const number = Number.parseInt(rawNumber, 10);
  if (!Number.isSafeInteger(number) || number < 1) return null;
  return { url: trimmed, owner, repo, number };
}

/** Splits `text` into prose segments and standalone GitHub PR URLs, ignoring fenced code blocks. */
export function splitStandalonePrLinks(text: string, streaming = false): PrSplitSegment[] {
  const segments: PrSplitSegment[] = [];
  const lines = text.split("\n");
  let words: string[] = [];
  let fence: Fence | null = null;

  const flush = () => {
    const joined = words.join("\n");
    if (joined.trim()) segments.push({ kind: "text", text: joined });
    words = [];
  };

  lines.forEach((line, index) => {
    const unfinished = streaming && index === lines.length - 1;
    let isFence: boolean;
    [fence, isFence] = fenceAfter(fence, line);
    const target = !isFence && fence === null && !unfinished ? parseStandalonePrUrl(line) : null;
    if (!target) {
      words.push(line);
      return;
    }
    flush();
    segments.push({ kind: "pr", target });
  });

  flush();
  return segments;
}
