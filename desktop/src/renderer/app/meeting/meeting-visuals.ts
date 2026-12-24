// Shared-screen visual helpers for a meeting's write-up: timestamps, tag parsing and nearby quotes.
import type { MeetingTranscriptTurn, WriteUpVisual } from "../../api/meeting";

const SCREEN_TAG = /\[screen\s+([A-Za-z0-9_-]+)(?:\s+[^\]]*)?\]/gi;

export interface SummaryBlock {
  /** Clean markdown text with any `[screen ...]` tags stripped. */
  text: string;
  /** Matched visuals referenced by this block, in order of appearance. */
  visuals: WriteUpVisual[];
}

interface ParsedSummary {
  /** True when the summary contained at least one `[screen ...]` tag. */
  hasVisualTags: boolean;
  /** Ordered blocks combining clean prose with any inline-referenced visuals. */
  blocks: SummaryBlock[];
  /** Kept visuals not referenced inline in `summary`, in their original order. */
  unreferenced: WriteUpVisual[];
}

interface VisualQuote {
  speaker: string | null;
  text: string;
  atSec: number;
}

/** Formats seconds from recording start as MM:SS (for example, 754 -> "12:34"). */
export function formatVisualTime(atSec: number): string {
  const safe = Number.isFinite(atSec) && atSec > 0 ? Math.floor(atSec) : 0;
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function cleanLineAfterStrip(raw: string): string {
  const stripped = raw.replace(SCREEN_TAG, "");
  const match = /^([ \t]*)(.*)$/.exec(stripped);
  if (!match) return "";
  const indent = match[1] ?? "";
  const rest = (match[2] ?? "")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/[ \t]+([.,;:!?])/g, "$1")
    .trim();
  return rest ? `${indent}${rest}` : "";
}

/** Splits a summary into clean markdown blocks with matched inline and unreferenced visuals. */
export function parseSummaryBlocks(
  summary: string,
  visuals: readonly WriteUpVisual[],
): ParsedSummary {
  if (!summary) {
    return { hasVisualTags: false, blocks: [], unreferenced: [...visuals] };
  }
  const byTag = new Map<string, WriteUpVisual>();
  for (const visual of visuals) byTag.set(visual.tag.toLowerCase(), visual);

  const lines = summary.split(/\r?\n/);
  const blocks: SummaryBlock[] = [];
  const referencedTags = new Set<string>();
  let hasVisualTags = false;
  let buffer: string[] = [];

  const flush = (attached: WriteUpVisual[]) => {
    const text = buffer.join("\n").trim();
    buffer = [];
    if (text || attached.length > 0) blocks.push({ text, visuals: attached });
  };

  for (const line of lines) {
    const matches = [...line.matchAll(SCREEN_TAG)];
    if (matches.length === 0) {
      buffer.push(line);
      continue;
    }
    hasVisualTags = true;
    const cleaned = cleanLineAfterStrip(line);
    const attached: WriteUpVisual[] = [];
    const seenInLine = new Set<string>();
    for (const match of matches) {
      const key = (match[1] ?? "").toLowerCase();
      const found = byTag.get(key);
      if (!found || seenInLine.has(key)) continue;
      seenInLine.add(key);
      referencedTags.add(key);
      attached.push(found);
    }
    if (cleaned) buffer.push(cleaned);
    if (attached.length > 0) flush(attached);
  }
  flush([]);

  const unreferenced = visuals.filter((v) => !referencedTags.has(v.tag.toLowerCase()));
  return { hasVisualTags, blocks, unreferenced };
}

/** Finds the closest spoken transcript turn within `windowSec` seconds of `atSec`. */
export function quoteNearVisual(
  turns: readonly MeetingTranscriptTurn[],
  atSec: number,
  windowSec = 45,
): VisualQuote | null {
  let best: VisualQuote | null = null;
  let bestDelta = Infinity;
  for (const turn of turns) {
    if (turn.atSec === null) continue;
    const text = turn.text.trim();
    if (!text) continue;
    const delta = Math.abs(turn.atSec - atSec);
    if (delta <= windowSec && delta < bestDelta) {
      bestDelta = delta;
      best = { speaker: turn.speaker, text, atSec: turn.atSec };
    }
  }
  return best;
}
