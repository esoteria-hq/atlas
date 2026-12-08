// Shared database, epoch, chat-index and handle helpers for Messages (~/Library/Messages/chat.db).
import type { DatabaseSync } from "node:sqlite";
import type { ImessageService } from "../../contract/generated";
import { isStringOrNull } from "../../shared/narrow";
import { DeviceRefused } from "../device/asks";

/** Messages counts time in nanoseconds since 2001 (seconds in rows from before macOS 10.13). */
export const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);

const NO_PERMISSION =
  "Atlas can't read Messages on this Mac yet. Turn on Atlas in System Settings," +
  " Privacy & Security, Full Disk Access, then reopen Atlas.";

const CHATS = `
  SELECT ROWID AS chat_id, guid, service_name AS service, display_name AS name,
    chat_identifier AS identifier FROM chat`;
const PEOPLE = `
  SELECT chj.chat_id AS chat_id, h.id AS handle FROM chat_handle_join chj
  JOIN handle h ON h.ROWID = chj.handle_id ORDER BY chj.chat_id, h.ROWID`;

/** A conversation in Messages: its id, guid (a group's address to send to), the service it uses,
 * its name as the user reads it and everyone in it besides the user. */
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

export function apple(unixMs: number): bigint {
  return BigInt(Math.round(unixMs - APPLE_EPOCH_MS)) * 1_000_000n;
}

/** The service a conversation goes over: SMS or RCS as Messages names it, else iMessage. */
function serviceOf(named: string | null): ImessageService {
  return named === "SMS" || named === "RCS" ? named : "iMessage";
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
