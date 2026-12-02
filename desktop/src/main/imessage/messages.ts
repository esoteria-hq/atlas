// iMessage on this Mac, read from Messages' own database (~/Library/Messages/chat.db) at the moment
// the engine asks (old Atlas apps/desktop/src/main/messages-reader.ts, without its copies): opened
// read-only through Node's own SQLite with bound parameters, iMessage and SMS alike, reactions and
// system rows left out, a text's words from `text` or else its attributedBody. Atlas.app needs
// Full Disk Access for it; a database it can't open says so.
import { homedir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import type {
  ImessageAttachment,
  ImessageService,
  Reaction,
  TextMessage,
} from "../../contract/generated";
import { attachmentsOf } from "./attachments";
import { activity, listChats } from "./chats";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { plainQuotes } from "../plain-quotes";
import { isStringOrNull } from "../../shared/narrow";
import {
  eventWords,
  isoOf,
  tapbacks,
  type Whole,
  wholeOf,
  type WholeQuery,
  wholeQuery,
} from "./threads";
import { readAttributedBody } from "./typedstream";

export const CHAT_DB = join(homedir(), "Library", "Messages", "chat.db");
export const FULL_DISK_ACCESS =
  "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles";

export interface MessagesPorts {
  open(): DatabaseSync;
  now(): Date;
  /** The user's home folder, where Messages' paths to files start; none: files read as not here. */
  home?: string;
  /** The most texts one search looks through before it hands back a cursor (SCAN_ROWS). */
  scanRows?: number;
  /** The Mac's Contacts name for each handle it knows, for a read asked `full`. */
  names?: (handles: string[]) => Promise<Record<string, string>>;
}

/** Messages counts time in nanoseconds since 2001 (seconds in rows from before macOS 10.13). */
const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);
/** A search looks through every text there is, newest first, this many at a time, and at most
 * this many before it hands back a cursor to go on from. */
const SCAN_BATCH = 2_000;
const SCAN_ROWS = 50_000;
const NO_PERMISSION =
  "Atlas can't read Messages on this Mac yet. Turn on Atlas in System Settings," +
  " Privacy & Security, Full Disk Access, then reopen Atlas.";

/** Texts in a window; read whole (`whole`), with what a whole read adds and tapbacks left out
 * rather than every associated row, and with a group's events too where `events`. `date` as text:
 * Messages' nanoseconds don't fit a JavaScript number. */
const texts = (whole: WholeQuery | null, events = false) => `
  SELECT m.text AS text, m.attributedBody AS body, m.is_from_me AS from_me, m.service AS service,
    CASE WHEN m.date > 1000000000000 THEN m.date / 1000000 ELSE m.date * 1000 END AS ms,
    h.id AS handle, cmj.chat_id AS chat_id, CAST(m.date AS TEXT) AS date, m.ROWID AS id
    ${whole ? `, m.item_type AS item_type, ${whole.columns}` : ""}
  FROM message m
  JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
  LEFT JOIN handle h ON h.ROWID = m.handle_id
  ${whole?.join ?? ""}
  WHERE m.date >= ? AND m.date < ?
    AND COALESCE(m.associated_message_type, 0) ${whole ? "NOT BETWEEN 2000 AND 3999" : "= 0"}
    ${events ? "" : "AND COALESCE(m.item_type, 0) = 0"}`;
/** Texts before a place (a time, then a row), newest first, each holding every one of
 * `fragments` in its text or its attributedBody's bytes: a cheap check in SQL before a text is
 * decoded and matched for real. */
const search = (whole: WholeQuery | null, fragments: number) => `${texts(whole)}
  ${Array.from(
    { length: fragments },
    () =>
      "AND (instr(lower(COALESCE(m.text, '')), ?) > 0" +
      " OR instr(lower(CAST(m.attributedBody AS TEXT)), ?) > 0)",
  ).join("\n  ")}
  AND (m.date < ? OR (m.date = ? AND m.ROWID < ?))
  ORDER BY m.date DESC, m.ROWID DESC LIMIT ?`;
// The first text there is, in ms since 2001.
const FIRST = `SELECT MIN(CASE WHEN date > 1000000000000 THEN date / 1000000 ELSE date * 1000 END)
  AS ms FROM message`;
const read = (whole: WholeQuery | null) => `${texts(whole, whole !== null)}
  AND cmj.chat_id = ? AND (m.date < ? OR (m.date = ? AND m.ROWID < ?))
  ORDER BY m.date DESC, m.ROWID DESC LIMIT ?`;
const CHATS = `
  SELECT ROWID AS chat_id, guid, service_name AS service, display_name AS name,
    chat_identifier AS identifier FROM chat`;
const PEOPLE = `
  SELECT chj.chat_id AS chat_id, h.id AS handle FROM chat_handle_join chj
  JOIN handle h ON h.ROWID = chj.handle_id ORDER BY chj.chat_id, h.ROWID`;
// In seconds: Messages' nanoseconds don't fit a JavaScript number.
const LATEST =
  "SELECT MAX(message_date) / 1000000000 AS latest FROM chat_message_join WHERE chat_id = ?";

interface Row {
  /** A whole read's columns; null otherwise. */
  whole: Whole | null;
  text: string | null;
  body: Uint8Array | null;
  from_me: number;
  service: string | null;
  ms: number;
  handle: string | null;
  chat_id: number;
  date: string;
  id: number;
}

/** A text's row as `texts` selects it (read whole: with its whole columns), or none for a row in
 * another shape. */
const rowOf =
  (whole: boolean) =>
  (row: Record<string, unknown>): Row[] => {
    const read = whole ? wholeOf(row) : null;
    if (whole && !read) return [];
    return plainRowOf(row).map((plain) => ({ ...plain, whole: read }));
  };

function plainRowOf(row: Record<string, unknown>): Omit<Row, "whole">[] {
  const { text, body, from_me, service, ms, handle, chat_id, date, id } = row;
  if (
    !isStringOrNull(text) ||
    !(body === null || body instanceof Uint8Array) ||
    typeof from_me !== "number" ||
    !isStringOrNull(service) ||
    typeof ms !== "number" ||
    !isStringOrNull(handle) ||
    typeof chat_id !== "number" ||
    typeof date !== "string" ||
    typeof id !== "number"
  )
    return [];
  return [{ text, body, from_me, service, ms, handle, chat_id, date, id }];
}

/** A conversation in Messages: its id, guid (a group's address to send to), the service it uses,
 * its name as the rep reads it and everyone in it besides the rep. */
export interface Chat {
  chatId: string;
  guid: string;
  service: ImessageService;
  name: string;
  /** The name the user gave it in Messages; empty for one named by its people. */
  given: string;
  group: boolean;
  people: string[];
}

type MessagesHandlers = Pick<
  DeviceHandlers,
  "imessage.search" | "imessage.read" | "imessage.chats" | "imessage.activity"
>;

export const chatDb = (): DatabaseSync => new DatabaseSync(CHAT_DB, { readOnly: true });

export function imessages(ports: MessagesPorts): MessagesHandlers {
  return {
    "imessage.chats": async (params) =>
      named(
        ports,
        true,
        reading(ports, (db) => listChats(db, params)),
      ),
    "imessage.activity": async (params) =>
      reading(ports, (db) => activity(db, params, ports.now())),
    "imessage.search": async ({ query, person, after, before, limit, full, cursor }) =>
      named(
        ports,
        full,
        reading(ports, (db) => {
          const whole = full ? wholeQuery(db) : null;
          const words = plainQuotes((query ?? "").toLowerCase())
            .split(/\s+/)
            .filter(Boolean);
          const chats = chatsOf(db);
          const scanned = scan(db, ports, {
            whole,
            words,
            person,
            from: after ? Date.parse(after) : APPLE_EPOCH_MS,
            to: before ? Date.parse(before) : ports.now().getTime() + 60_000,
            limit,
            place: cursor ? readCursor(cursor) : null,
            chats,
          });
          const shown = scanned.matches.slice(0, limit);
          const files = whole
            ? attachmentsOf(
                db,
                shown.map(({ row }) => row.id),
                ports.home ?? "",
              )
            : null;
          // A full page goes on after its last text; one stopped short, after what it looked at.
          const next =
            scanned.matches.length > limit ? (shown.at(-1)?.row ?? null) : scanned.stopped;
          // Searched from the window's start, unless it stopped at its most texts first.
          const reached = scanned.stopped
            ? scanned.stopped.ms
            : after
              ? Date.parse(after) - APPLE_EPOCH_MS
              : Number(db.prepare(FIRST).get()?.ms ?? 0);
          return {
            messages: shown.flatMap(({ row }) => textOf(row, chats, false, undefined, files) ?? []),
            more: next !== null,
            searched_from: new Date(reached + APPLE_EPOCH_MS).toISOString(),
            ...(full ? { next_cursor: next ? writeCursor(next) : null } : {}),
          };
        }),
      ),
    "imessage.read": async ({ chat_id, person, before, limit, cursor, include_ids, full }) =>
      named(
        ports,
        full,
        reading(ports, (db) => {
          const whole = full ? wholeQuery(db) : null;
          const after = cursor ? readCursor(cursor) : null;
          const chats = chatsOf(db);
          const chat = chat_id ? chats.get(chat_id) : oneToOneWith(db, chats, person ?? "");
          if (!chat) {
            throw new DeviceRefused(
              "not_found",
              chat_id
                ? "There's no such conversation in Messages."
                : `There's no conversation with ${person} in Messages.`,
            );
          }
          const to = before ? Date.parse(before) : ports.now().getTime() + 60_000;
          const [date, id] = after ?? [apple(to), 0];
          const found = db
            .prepare(read(whole))
            .all(0n, apple(to), Number(chat.chatId), date, date, id, limit + 1);
          const shown = found.flatMap(rowOf(whole !== null)).slice(0, limit);
          const oldest = shown.at(-1);
          const reactions =
            whole && oldest
              ? tapbacks(db, Number(chat.chatId), BigInt(oldest.date), whole.emoji)
              : new Map<string, Reaction[]>();
          const files = whole
            ? attachmentsOf(
                db,
                shown.map((row) => row.id),
                ports.home ?? "",
              )
            : null;
          return {
            conversation: {
              chat_id: chat.chatId,
              name: chat.name,
              group: chat.group,
              people: chat.people,
              service: chat.service,
            },
            messages: shown
              .map((row) => textOf(row, chats, include_ids ?? false, reactions, files))
              .filter((t): t is TextMessage => !!t),
            more: found.length > limit,
            next_cursor: oldest && found.length > limit ? writeCursor(oldest) : null,
          };
        }),
      ),
  };
}

interface Shown {
  messages?: TextMessage[];
  conversation?: { people: string[] };
  chats?: { people: string[] }[];
}

/** `result` with the Mac's Contacts name for each handle it shows (senders, people, those who
 * reacted and those mentioned), when asked `full` and Contacts knows any. */
async function named<T extends Shown>(
  ports: MessagesPorts,
  full: boolean | undefined,
  result: T,
): Promise<T & { names?: Record<string, string> }> {
  if (!full || !ports.names) return result;
  const handles = new Set<string>([
    ...(result.messages ?? []).flatMap((text) => [
      ...(text.from_me ? [] : [text.sender]),
      ...(text.mentions ?? []),
      ...(text.reactions ?? []).map((reaction) => reaction.sender),
    ]),
    ...(result.conversation?.people ?? []),
    ...(result.chats ?? []).flatMap((chat) => chat.people),
  ]);
  handles.delete("me");
  handles.delete("unknown");
  const names = await ports.names([...handles]);
  return Object.keys(names).length ? { ...result, names } : result;
}

/** Whether Atlas can read Messages here; macOS has no prompt for it, only System Settings. */
export function messagesAccess(open: () => DatabaseSync): "allowed" | "needs_permission" {
  try {
    const db = open();
    try {
      db.prepare("SELECT 1 FROM message LIMIT 1").get();
    } finally {
      db.close();
    }
    return "allowed";
  } catch {
    return "needs_permission";
  }
}

/** `read` over the database, opened for it and closed after; one Atlas can't open means macOS
 * hasn't given Atlas Full Disk Access. */
export function reading<T>(ports: { open(): DatabaseSync }, read: (db: DatabaseSync) => T): T {
  let db: DatabaseSync;
  try {
    db = ports.open();
  } catch {
    throw new DeviceRefused("no_permission", NO_PERMISSION);
  }
  try {
    return read(db);
  } finally {
    db.close();
  }
}

/** A text's place in its conversation: its time as Messages keeps it, then its row. */
function writeCursor(row: Row): string {
  return Buffer.from(JSON.stringify([row.date, row.id])).toString("base64url");
}

function readCursor(cursor: string): [bigint, number] {
  try {
    const place: unknown = JSON.parse(Buffer.from(cursor, "base64url").toString());
    const parts: unknown[] = Array.isArray(place) ? place : [];
    const [date, id] = parts;
    if (
      typeof date === "string" &&
      /^-?\d+$/.test(date) &&
      typeof id === "number" &&
      Number.isInteger(id)
    ) {
      return [BigInt(date), id];
    }
  } catch {
    // Refused below.
  }
  throw new DeviceRefused("bad_request", "That cursor isn't one Messages on this Mac gave.");
}

/** A moment as Messages' `date` column counts it. */
export function apple(unixMs: number): bigint {
  return BigInt(Math.round(unixMs - APPLE_EPOCH_MS)) * 1_000_000n;
}

export function chatsOf(db: DatabaseSync): Map<string, Chat> {
  const people = new Map<string, string[]>();
  for (const row of db.prepare(PEOPLE).all()) {
    if (typeof row.chat_id !== "number" || typeof row.handle !== "string") continue;
    const id = String(row.chat_id);
    people.set(id, [...(people.get(id) ?? []), row.handle]);
  }
  const chats = new Map<string, Chat>();
  for (const row of db.prepare(CHATS).all()) {
    if (
      typeof row.chat_id !== "number" ||
      typeof row.guid !== "string" ||
      !isStringOrNull(row.service) ||
      !isStringOrNull(row.name) ||
      !isStringOrNull(row.identifier)
    )
      continue;
    const chatId = String(row.chat_id);
    const them = people.get(chatId) ?? [];
    const group = them.length > 1;
    const name = row.name?.trim() || (group ? them.join(", ") : (them[0] ?? row.identifier ?? ""));
    const service = serviceOf(row.service);
    const given = row.name?.trim() ?? "";
    chats.set(chatId, { chatId, guid: row.guid, service, name, given, group, people: them });
  }
  return chats;
}

/** The service a conversation goes over: SMS or RCS as Messages names it, else iMessage. */
function serviceOf(named: string | null): ImessageService {
  return named === "SMS" || named === "RCS" ? named : "iMessage";
}

function textOf(
  row: Row,
  chats: Map<string, Chat>,
  includeIds = false,
  reactions = new Map<string, Reaction[]>(),
  files: Map<number, ImessageAttachment[]> | null = null,
): TextMessage | null {
  const chat = chats.get(String(row.chat_id));
  if (!chat) return null;
  const body = row.text?.trim() ? null : readAttributedBody(row.body);
  const words = row.text?.trim() ? row.text : body?.text;
  const shown: TextMessage = {
    ...(includeIds ? { message_id: String(row.id) } : {}),
    chat_id: chat.chatId,
    chat: chat.name,
    group: chat.group,
    sender: row.from_me ? "me" : (row.handle ?? "unknown"),
    from_me: row.from_me === 1,
    sent: new Date(row.ms + APPLE_EPOCH_MS).toISOString(),
    service: row.service ?? "iMessage",
    text: words?.trim() ? words : "[an attachment]",
  };
  const whole = row.whole;
  if (!whole) return shown;
  if (whole.itemType !== 0) return { ...shown, text: eventWords(whole), event: true };
  const reacted = whole.guid ? reactions.get(whole.guid) : undefined;
  const carried = files?.get(row.id) ?? [];
  return {
    ...shown,
    ...(carried.length && !words?.trim() ? { text: "" } : {}),
    ...(whole.unsentMs !== null && !words?.trim() ? { text: "[unsent]" } : {}),
    ...(whole.guid ? { guid: whole.guid } : {}),
    ...(reacted?.length ? { reactions: reacted } : {}),
    ...(whole.replyTo ? { reply_to: whole.replyTo } : {}),
    ...(body?.mentions.length ? { mentions: body.mentions } : {}),
    ...(whole.editedMs !== null ? { edited_at: isoOf(whole.editedMs) } : {}),
    ...(whole.unsentMs !== null ? { unsent_at: isoOf(whole.unsentMs) } : {}),
    ...(carried.length ? { attachments: carried } : {}),
  };
}

/** A text's row from `person`, or from the user in a conversation `person` is in: told from its
 * row alone, before its words are decoded. */
function isWith(row: Row, chats: Map<string, Chat>, person: string): boolean {
  if (!row.from_me) return sameHandle(row.handle ?? "", person);
  const people = chats.get(String(row.chat_id))?.people ?? [];
  return people.some((handle) => sameHandle(handle, person));
}

function oneToOneWith(
  db: DatabaseSync,
  chats: Map<string, Chat>,
  person: string,
): Chat | undefined {
  const theirs = [...chats.values()].filter(
    (chat) => !chat.group && chat.people.some((handle) => sameHandle(handle, person)),
  );
  const latest = (chat: Chat) => Number(db.prepare(LATEST).get(Number(chat.chatId))?.latest ?? 0);
  return theirs.sort((a, b) => latest(b) - latest(a))[0];
}

/** Two handles are one person: emails alike in any case; numbers both in international form by
 * every digit, so another country's number ending in the same digits is someone else; a number
 * written without its country by its last ten digits. */
export function sameHandle(a: string, b: string): boolean {
  if (a.includes("@") || b.includes("@")) return a.trim().toLowerCase() === b.trim().toLowerCase();
  const international = a.trim().startsWith("+") && b.trim().startsWith("+");
  const digits = (handle: string) => {
    const all = handle.replace(/\D/g, "");
    return international ? all : all.slice(-10);
  };
  return digits(a).length >= 7 && digits(a) === digits(b);
}

interface Scan {
  whole: WholeQuery | null;
  words: string[];
  person: string | null;
  from: number;
  to: number;
  limit: number;
  place: [bigint, number] | null;
  chats: Map<string, Chat>;
}

/** Looks through texts newest first from `place` (else `to`), a batch at a time, until one more
 * than a page matches, every text is looked at, or `scanRows` were: the matches, and where it
 * stopped when that was before the oldest text. */
function scan(
  db: DatabaseSync,
  ports: MessagesPorts,
  { whole, words, person, from, to, limit, place, chats }: Scan,
): { matches: { row: Row }[]; stopped: Row | null } {
  const fragments = words.flatMap((word) => {
    const longest = (word.match(/[a-z0-9]+/g) ?? []).sort((a, b) => b.length - a.length)[0];
    return longest && longest.length >= 2 ? [longest, longest] : [];
  });
  const most = ports.scanRows ?? SCAN_ROWS;
  const query = db.prepare(search(whole, fragments.length / 2));
  let [date, id] = place ?? [apple(to), 0];
  const matches: { row: Row }[] = [];
  let looked = 0;
  let last: Row | null = null;
  while (matches.length <= limit && looked < most) {
    const asked = Math.min(SCAN_BATCH, most - looked);
    const batch = query.all(apple(from), apple(to), ...fragments, date, date, id, asked);
    const rows = batch.flatMap(rowOf(whole !== null));
    looked += batch.length;
    for (const row of rows) {
      // Someone else's text is passed over before its words are decoded, the slow part.
      if (person && !isWith(row, chats, person)) continue;
      const text = textOf(row, chats);
      const said = plainQuotes((text?.text ?? "").toLowerCase());
      if (text && words.every((word) => said.includes(word))) matches.push({ row });
    }
    last = rows.at(-1) ?? last;
    if (batch.length < asked || !last) return { matches, stopped: null };
    [date, id] = [BigInt(last.date), last.id];
  }
  return { matches, stopped: matches.length > limit ? null : last };
}
