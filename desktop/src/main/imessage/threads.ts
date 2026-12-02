// A conversation read whole, as Grok Bot reads one: each text's guid, its tapbacks folded onto it
// (2000–2999 adds one, 3000–3999 takes the matching one back), the text it replies to, its edit and
// unsend times, the handles it mentions, and a group's events (someone added, removed or leaving,
// the group renamed) as what happened. Columns an older macOS's Messages lacks read as none.
import type { DatabaseSync } from "node:sqlite";
import type { Reaction, ReactionKind } from "../../contract/generated";
import { isStringOrNull } from "../../shared/narrow";

/** The columns a whole read takes beyond a text's own, each NULL where this Messages has none. */
const COLUMNS = [
  "guid",
  "associated_message_guid",
  "associated_message_emoji",
  "group_title",
  "group_action_type",
  "other_handle",
  "thread_originator_guid",
  "date_edited",
  "date_retracted",
] as const;
type Column = (typeof COLUMNS)[number];
const TIMES = new Set<Column>(["date_edited", "date_retracted"]);

/** What a whole read adds to a text's query: `m.<column> AS <column>` for each column this
 * Messages has (`NULL AS <column>` for the rest) with the handle a group event names as `other`,
 * and the join that handle needs; and whether tapbacks keep their emoji here. */
export interface WholeQuery {
  columns: string;
  join: string;
  emoji: boolean;
}

export function wholeQuery(db: DatabaseSync): WholeQuery {
  const has = new Set(
    db
      .prepare("SELECT name FROM pragma_table_info('message')")
      .all()
      .flatMap((row) => (typeof row.name === "string" ? [row.name] : [])),
  );
  const columns = COLUMNS.map((column) => {
    if (!has.has(column)) return `NULL AS ${column}`;
    // Times in ms since 2001, as `date` is read: Messages' nanoseconds don't fit a JS number.
    if (TIMES.has(column))
      return `CASE WHEN m.${column} > 1000000000000 THEN m.${column} / 1000000 ELSE m.${column} * 1000 END AS ${column}`;
    return `m.${column} AS ${column}`;
  });
  const other = has.has("other_handle");
  return {
    columns: [...columns, other ? "oh.id AS other" : "NULL AS other"].join(", "),
    join: other ? "LEFT JOIN handle oh ON oh.ROWID = m.other_handle" : "",
    emoji: has.has("associated_message_emoji"),
  };
}

export interface Whole {
  guid: string | null;
  itemType: number;
  groupTitle: string | null;
  groupAction: number;
  /** The handle a group event added or removed. */
  other: string | null;
  replyTo: string | null;
  editedMs: number | null;
  unsentMs: number | null;
}

/** The whole read's columns of a row, or null for a row in another shape. */
export function wholeOf(row: Record<string, unknown>): Whole | null {
  const text = (column: Column | "other") => {
    const value = row[column];
    return isStringOrNull(value) ? value : undefined;
  };
  const guid = text("guid");
  const title = text("group_title");
  const other = text("other");
  const replyTo = text("thread_originator_guid");
  if (guid === undefined || title === undefined || other === undefined || replyTo === undefined)
    return null;
  return {
    guid,
    itemType: numberOf(row.item_type),
    groupTitle: title,
    groupAction: numberOf(row.group_action_type),
    other,
    replyTo,
    editedMs: appleMs(row.date_edited),
    unsentMs: appleMs(row.date_retracted),
  };
}

const numberOf = (value: unknown): number =>
  typeof value === "number" ? value : typeof value === "bigint" ? Number(value) : 0;

const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);

/** A time the query read as ms since 2001, as Unix ms; 0 or none is null. */
function appleMs(value: unknown): number | null {
  const ms = numberOf(value);
  return ms ? ms + APPLE_EPOCH_MS : null;
}

/** What a group event says happened, after who did it. */
export function eventWords(whole: Whole): string {
  const other = whole.other ?? "someone";
  if (whole.itemType === 1) return whole.groupAction === 1 ? `removed ${other}` : `added ${other}`;
  if (whole.itemType === 2)
    return whole.groupTitle
      ? `named the conversation “${whole.groupTitle}”`
      : "took the conversation's name off";
  if (whole.itemType === 3) {
    if (whole.groupAction === 1) return "changed the group photo";
    if (whole.groupAction === 2) return "removed the group photo";
    return "left the conversation";
  }
  return "changed something in the conversation";
}

const KINDS: ReactionKind[] = [
  "love",
  "like",
  "dislike",
  "laugh",
  "emphasis",
  "question",
  "emoji",
  "sticker",
];

const TAPBACKS = (emoji: string) => `
  SELECT m.associated_message_guid AS target, m.associated_message_type AS type, ${emoji} AS emoji,
    m.is_from_me AS from_me, h.id AS handle
  FROM message m
  JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
  LEFT JOIN handle h ON h.ROWID = m.handle_id
  WHERE cmj.chat_id = ? AND m.associated_message_type BETWEEN 2000 AND 3999 AND m.date >= ?
  ORDER BY m.date, m.ROWID`;

/** The tapbacks on texts in conversation `chatId` since `since` (Messages' time), standing now,
 * by the guid of the text each is on. */
export function tapbacks(
  db: DatabaseSync,
  chatId: number,
  since: bigint,
  emojiColumn: boolean,
): Map<string, Reaction[]> {
  const on = new Map<string, Reaction[]>();
  const rows = db
    .prepare(TAPBACKS(emojiColumn ? "m.associated_message_emoji" : "NULL"))
    .all(chatId, since);
  for (const row of rows) {
    const target = targetOf(row.target);
    const type = numberOf(row.type);
    if (!target || !isStringOrNull(row.handle) || !isStringOrNull(row.emoji)) continue;
    const sender = numberOf(row.from_me) === 1 ? "me" : (row.handle ?? "unknown");
    const standing = on.get(target) ?? [];
    if (type >= 3000) {
      // The newest matching tapback is the one taken back.
      for (let at = standing.length - 1; at >= 0; at--) {
        const each = standing[at];
        if (
          each &&
          each.kind === KINDS[type - 3000] &&
          each.sender === sender &&
          (each.emoji ?? null) === row.emoji
        ) {
          standing.splice(at, 1);
          break;
        }
      }
    } else {
      const kind = KINDS[type - 2000];
      if (!kind) continue;
      standing.push({ kind, sender, ...(row.emoji ? { emoji: row.emoji } : {}) });
    }
    on.set(target, standing);
  }
  return on;
}

/** The guid a tapback is on: "p:0/<guid>" for a part of a text, "bp:<guid>" for the whole. */
function targetOf(value: unknown): string | null {
  if (typeof value !== "string" || !value) return null;
  const slash = value.lastIndexOf("/");
  return slash >= 0 ? value.slice(slash + 1) : value.replace(/^bp:/, "");
}

/** ISO 8601 in UTC for a Unix ms time, or null. */
export const isoOf = (ms: number | null): string | null =>
  ms === null ? null : new Date(ms).toISOString();
