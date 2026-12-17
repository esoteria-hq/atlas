// Pure @ mention query parsing, caret replacement, and relevance ranking for Composer.
import type { IconName } from "../../components/icon";

export interface MentionRange {
  start: number;
  end: number;
  query: string;
}

export interface MentionItem {
  id: string;
  group: "app" | "rolodex" | "doc" | "file";
  label: string;
  detail: string;
  status?: "connected" | "connect";
  icon: IconName;
  connectorId?: string;
}

const MAX_QUERY_LENGTH = 40;
const DEFAULT_MAX_TOTAL = 12;
const WORD_SPLIT = /[\s\-_./@]+/;
const GROUP_ORDER: Record<MentionItem["group"], number> = {
  app: 0,
  file: 1,
  rolodex: 2,
  doc: 3,
};

function validTriggerChar(ch: string | undefined): boolean {
  return ch === undefined || /\s/.test(ch) || ch === "(" || ch === "[";
}

/** Finds the active `@query` ending at `caret`, or null when outside a valid mention trigger. */
export function activeMention(text: string, caret: number): MentionRange | null {
  if (!Number.isFinite(caret)) return null;
  const end = Math.max(0, Math.min(text.length, Math.trunc(caret)));
  if (end === 0) return null;

  for (let i = end - 1; i >= 0; i--) {
    const ch = text[i];
    if (ch === "\n" || ch === "\r") return null;
    if (ch === "@") {
      if (!validTriggerChar(text[i - 1])) return null;
      const query = text.slice(i + 1, end);
      if (query.includes("  ") || query.length > MAX_QUERY_LENGTH) return null;
      return { start: i, end, query };
    }
    if (end - i > MAX_QUERY_LENGTH + 1) return null;
  }
  return null;
}

/** Replaces `[range.start, range.end)` with `@label ` without creating a double space. */
export function applyMention(
  text: string,
  range: MentionRange,
  label: string,
): { text: string; caret: number } {
  const start = Math.max(0, Math.min(text.length, range.start));
  const end = Math.max(start, Math.min(text.length, range.end));
  const before = text.slice(0, start);
  const after = text.slice(end);
  const tail = after.startsWith(" ") ? after.slice(1) : after;
  const inserted = `@${label} `;
  return {
    text: `${before}${inserted}${tail}`,
    caret: before.length + inserted.length,
  };
}

function statusRank(item: MentionItem): number {
  if (item.group !== "app") return 0;
  return item.status === "connected" ? 0 : 1;
}

function matchScore(item: MentionItem, q: string): number | null {
  const label = item.label.toLowerCase();
  if (label === q) return 0;
  if (label.startsWith(q)) return 1;
  if (label.split(WORD_SPLIT).some((word) => word.startsWith(q))) return 2;
  if (label.includes(q)) return 3;

  const detail = item.detail.toLowerCase();
  if (!detail) return null;
  if (detail === q) return 4;
  if (detail.startsWith(q)) return 5;
  if (detail.split(WORD_SPLIT).some((word) => word.startsWith(q))) return 6;
  if (detail.includes(q)) return 7;
  return null;
}

/** Ranks and caps mention suggestions, prioritizing label prefix matches and connected apps. */
export function rankMentions(
  items: readonly MentionItem[],
  query: string,
  maxTotal = DEFAULT_MAX_TOTAL,
): MentionItem[] {
  const limit = Math.max(0, Math.trunc(maxTotal));
  if (limit === 0) return [];

  const q = query.trim().toLowerCase();
  if (!q) {
    const ordered = [...items].sort(
      (a, b) => GROUP_ORDER[a.group] - GROUP_ORDER[b.group] || statusRank(a) - statusRank(b),
    );
    const groups: readonly MentionItem["group"][] = items.some((item) => item.group === "file")
      ? ["app", "file", "rolodex", "doc"]
      : ["app", "rolodex", "doc"];
    const perGroup = Math.max(1, Math.floor(limit / groups.length));
    const picked = new Set<number>();
    for (const group of groups) {
      let taken = 0;
      for (let i = 0; i < ordered.length && taken < perGroup && picked.size < limit; i++) {
        if (ordered[i]?.group === group) {
          picked.add(i);
          taken += 1;
        }
      }
    }
    for (let i = 0; i < ordered.length && picked.size < limit; i++) {
      picked.add(i);
    }
    return ordered.filter((_, index) => picked.has(index));
  }

  return items
    .map((item, index) => ({ item, index, score: matchScore(item, q) }))
    .filter((entry): entry is { item: MentionItem; index: number; score: number } => {
      return entry.score !== null;
    })
    .sort(
      (a, b) =>
        a.score - b.score ||
        GROUP_ORDER[a.item.group] - GROUP_ORDER[b.item.group] ||
        statusRank(a.item) - statusRank(b.item) ||
        a.index - b.index,
    )
    .slice(0, limit)
    .map((entry) => entry.item);
}
