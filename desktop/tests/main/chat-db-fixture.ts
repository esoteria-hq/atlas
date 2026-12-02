// A Messages database as a test builds it: the tables and columns Atlas reads, Priya's one-to-one,
// a named group and an unnamed one, texts of each kind (SMS, attributedBody only, a reaction, a
// system row, one older than the search window), and files attached as a test adds them.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";

const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);
/** Messages' time: nanoseconds since 2001. */
const at = (iso: string) => BigInt(Date.parse(iso) - APPLE_EPOCH_MS) * 1_000_000n;
export const NOW = new Date("2026-10-10T12:00:00Z");

export const PRIYA = "+15551234567";
export const SAM = "sam@acme.com";

/** A typedstream blob holding `words`, as Messages writes one with `text` left empty. */
function attributed(words: string): Buffer {
  const bytes = Buffer.from(words);
  return Buffer.concat([
    Buffer.from("\x04\x0bstreamtyped\x84\x84NSString\x01\x94\x84\x01+", "latin1"),
    Buffer.from([bytes.length]),
    bytes,
    Buffer.from([0x86, 0x84]),
  ]);
}

/** A fresh database file; its path. */
export function chatDbFixture(): string {
  const path = join(mkdtempSync(join(tmpdir(), "atlas-messages-")), "chat.db");
  const db = new DatabaseSync(path);
  db.exec(`
    CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
    CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, guid TEXT, chat_identifier TEXT,
      display_name TEXT, service_name TEXT);
    CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT, text TEXT, attributedBody BLOB,
      handle_id INTEGER, is_from_me INTEGER, date INTEGER, service TEXT,
      associated_message_type INTEGER DEFAULT 0, item_type INTEGER DEFAULT 0,
      associated_message_guid TEXT, associated_message_emoji TEXT, group_title TEXT,
      group_action_type INTEGER DEFAULT 0, other_handle INTEGER DEFAULT 0,
      thread_originator_guid TEXT, date_edited INTEGER DEFAULT 0,
      date_retracted INTEGER DEFAULT 0);
    CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER, message_date INTEGER);
    CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
    CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, guid TEXT, filename TEXT,
      transfer_name TEXT, mime_type TEXT, total_bytes INTEGER);
    CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);
    INSERT INTO handle VALUES (1, '${PRIYA}', 'iMessage'), (2, '${SAM}', 'iMessage');
    INSERT INTO chat VALUES
      (42, 'any;-;${PRIYA}', '${PRIYA}', '', 'iMessage'),
      (43, 'iMessage;+;chat99', 'chat99', 'Acme deal', 'iMessage'),
      (44, 'iMessage;+;chat100', 'chat100', '', 'iMessage');
    INSERT INTO chat_handle_join VALUES (42, 1), (43, 1), (43, 2), (44, 1), (44, 2);
  `);
  const add = db.prepare(
    "INSERT INTO message (ROWID, guid, text, attributedBody, handle_id, is_from_me, date," +
      " service, associated_message_type, item_type) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
  );
  const join_ = db.prepare("INSERT INTO chat_message_join VALUES (?, ?, ?)");
  const rows: [
    number,
    number,
    string | null,
    Buffer | null,
    number,
    number,
    string,
    string,
    number,
    number,
  ][] = [
    [1, 42, "Can we meet Thursday?", null, 0, 1, "2026-10-08T09:00:00Z", "iMessage", 0, 0],
    [2, 42, null, attributed("Thursday 3pm works"), 1, 0, "2026-10-09T09:00:00Z", "SMS", 0, 0],
    [3, 42, "Loved “Thursday 3pm works”", null, 1, 0, "2026-10-09T09:01:00Z", "iMessage", 2000, 0],
    [4, 43, "Pricing for Thursday attached", null, 2, 0, "2026-10-09T10:00:00Z", "iMessage", 0, 0],
    [5, 43, null, null, 0, 1, "2026-10-09T10:05:00Z", "iMessage", 0, 2],
    [6, 42, "Old Thursday news", null, 1, 0, "2026-06-01T09:00:00Z", "iMessage", 0, 0],
    [7, 44, "Hello all", null, 2, 0, "2026-10-09T11:00:00Z", "iMessage", 0, 0],
  ];
  for (const [id, chat, text, body, handle, fromMe, iso, service, reaction, item] of rows) {
    add.run(
      id,
      `G${id}`,
      text,
      body,
      fromMe ? 0 : handle,
      fromMe,
      at(iso),
      service,
      reaction,
      item,
    );
    join_.run(chat, id, at(iso));
  }
  db.close();
  return path;
}

/** A file in the database at `path` as Messages writes it once it takes one to send (or one that
 * arrived, `fromMe` false): a text in the conversation with the file at `filename` attached. */
export function addAttachment(
  path: string,
  { id, chat, filename, at: iso, fromMe = true }: AttachedFile,
): void {
  const db = new DatabaseSync(path);
  db.prepare(
    "INSERT INTO message (ROWID, text, handle_id, is_from_me, date, service)" +
      " VALUES (?, NULL, ?, ?, ?, 'iMessage')",
  ).run(id, fromMe ? 0 : 1, fromMe ? 1 : 0, at(iso));
  db.prepare("INSERT INTO chat_message_join VALUES (?, ?, ?)").run(chat, id, at(iso));
  db.prepare("INSERT INTO attachment (ROWID, filename) VALUES (?, ?)").run(id, filename);
  db.prepare("INSERT INTO message_attachment_join VALUES (?, ?)").run(id, id);
  db.close();
}

export interface AttachedFile {
  id: number;
  chat: number;
  filename: string;
  at: string;
  fromMe?: boolean;
}

/** More texts in the database at `path`, from Priya (or the rep) in a conversation, each at its
 * time to the nanosecond, as Messages keeps it. */
export function addTexts(
  path: string,
  texts: { id: number; chat: number; text: string; at: string; fromMe?: boolean }[],
): void {
  const db = new DatabaseSync(path);
  for (const { id, chat, text, at: iso, fromMe = false } of texts) {
    db.prepare(
      "INSERT INTO message (ROWID, text, handle_id, is_from_me, date, service)" +
        " VALUES (?, ?, ?, ?, ?, 'iMessage')",
    ).run(id, text, fromMe ? 0 : 1, fromMe ? 1 : 0, at(iso));
    db.prepare("INSERT INTO chat_message_join VALUES (?, ?, ?)").run(chat, id, at(iso));
  }
  db.close();
}

/** One row of Messages' message table, any kind, as a test writes it: a text, a tapback on another
 * (`associated_message_type` 2000–2999, taken back 3000–3999), a reply, an edited or unsent text,
 * or a group event (`item_type` not 0). `handle` is the sender's handle row (1 Priya, 2 Sam). */
export interface MessageRow {
  id: number;
  chat: number;
  at: string;
  text?: string | null;
  body?: Buffer | null;
  fromMe?: boolean;
  handle?: number;
  reaction?: { type: number; on: string; emoji?: string };
  replyTo?: string;
  edited?: string;
  unsent?: string;
  event?: { itemType: number; action?: number; title?: string; other?: number };
}

export function addRows(path: string, rows: MessageRow[]): void {
  const db = new DatabaseSync(path);
  const add = db.prepare(
    "INSERT INTO message (ROWID, guid, text, attributedBody, handle_id, is_from_me, date, service," +
      " associated_message_type, associated_message_guid, associated_message_emoji, item_type," +
      " group_action_type, group_title, other_handle, thread_originator_guid, date_edited," +
      " date_retracted) VALUES (?, ?, ?, ?, ?, ?, ?, 'iMessage', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
  );
  for (const row of rows) {
    const fromMe = row.fromMe ?? false;
    add.run(
      row.id,
      `G${row.id}`,
      row.text ?? null,
      row.body ?? null,
      fromMe ? 0 : (row.handle ?? 1),
      fromMe ? 1 : 0,
      at(row.at),
      row.reaction?.type ?? 0,
      row.reaction?.on ?? null,
      row.reaction?.emoji ?? null,
      row.event?.itemType ?? 0,
      row.event?.action ?? 0,
      row.event?.title ?? null,
      row.event?.other ?? 0,
      row.replyTo ?? null,
      row.edited ? at(row.edited) : 0,
      row.unsent ? at(row.unsent) : 0,
    );
    db.prepare("INSERT INTO chat_message_join VALUES (?, ?, ?)").run(row.chat, row.id, at(row.at));
  }
  db.close();
}

/** A file a text carries, as Messages keeps one it received or sent: `filename` where it is on
 * the Mac, written from the home folder (`~/Library/Messages/Attachments/…`). */
export interface TextFile {
  id: number;
  message: number;
  guid: string;
  name: string;
  filename: string;
  mime?: string;
  bytes?: number;
}

export function addFiles(path: string, files: TextFile[]): void {
  const db = new DatabaseSync(path);
  for (const file of files) {
    db.prepare(
      "INSERT INTO attachment (ROWID, guid, filename, transfer_name, mime_type, total_bytes)" +
        " VALUES (?, ?, ?, ?, ?, ?)",
    ).run(file.id, file.guid, file.filename, file.name, file.mime ?? null, file.bytes ?? null);
    db.prepare("INSERT INTO message_attachment_join VALUES (?, ?)").run(file.message, file.id);
  }
  db.close();
}
