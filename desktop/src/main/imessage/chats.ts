// The user's conversations in Messages as Grok Bot lists them (FindIMessageChats, IMessageActivity):
// each with when its newest row came, found by words of the name the user gave it (any case) or by
// a person in it;
// and each conversation's texts counted over a window, tapbacks and group events left out.
import type { DatabaseSync } from "node:sqlite";
import type {
  ImessageActivityChat,
  ImessageActivityParams,
  ImessageChat,
  ImessageChatsParams,
} from "../../contract/generated";
import { plainQuotes } from "../plain-quotes";
import { apple, type Chat, chatsOf, sameHandle } from "./messages";

const APPLE_EPOCH_MS = Date.UTC(2001, 0, 1);
/** Messages' newest row per conversation, as ms since 2001: its nanoseconds don't fit a JS
 * number. */
const LAST = `
  SELECT chat_id, MAX(CASE WHEN message_date > 1000000000000 THEN message_date / 1000000
    ELSE message_date * 1000 END) AS ms
  FROM chat_message_join GROUP BY chat_id`;
const ACTIVITY = `
  SELECT cmj.chat_id AS chat_id, COUNT(*) AS count, SUM(m.is_from_me) AS mine,
    MAX(CASE WHEN m.date > 1000000000000 THEN m.date / 1000000 ELSE m.date * 1000 END) AS ms
  FROM message m JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
  WHERE m.date >= ? AND m.date < ?
    AND COALESCE(m.associated_message_type, 0) NOT BETWEEN 2000 AND 3999
    AND COALESCE(m.item_type, 0) = 0
  GROUP BY cmj.chat_id ORDER BY ms DESC`;

const iso = (ms: number) => new Date(ms + APPLE_EPOCH_MS).toISOString();
const numberOf = (value: unknown) =>
  typeof value === "number" ? value : typeof value === "bigint" ? Number(value) : 0;

export function listChats(
  db: DatabaseSync,
  { name, person, limit }: ImessageChatsParams,
): { chats: ImessageChat[]; more: boolean } {
  const last = new Map<string, number>();
  for (const row of db.prepare(LAST).all()) last.set(String(row.chat_id), numberOf(row.ms));
  const words = plainQuotes((name ?? "").toLowerCase())
    .split(/\s+/)
    .filter(Boolean);
  const found = [...chatsOf(db).values()]
    .filter((chat) => {
      const named = plainQuotes(chat.given.toLowerCase());
      return words.every((word) => named.includes(word));
    })
    .filter((chat) => !person || chat.people.some((handle) => sameHandle(handle, person)))
    .sort((a, b) => (last.get(b.chatId) ?? 0) - (last.get(a.chatId) ?? 0));
  return {
    chats: found.slice(0, limit).map((chat) => {
      const ms = last.get(chat.chatId);
      return { ...shown(chat), service: chat.service, last: ms ? iso(ms) : null };
    }),
    more: found.length > limit,
  };
}

export function activity(
  db: DatabaseSync,
  { after, before, limit }: ImessageActivityParams,
  now: Date,
): { chats: ImessageActivityChat[]; more: boolean } {
  const chats = chatsOf(db);
  const to = before ? Date.parse(before) : now.getTime() + 60_000;
  const counted = db
    .prepare(ACTIVITY)
    .all(apple(Date.parse(after)), apple(to))
    .flatMap((row) => {
      const chat = chats.get(String(row.chat_id));
      if (!chat) return [];
      return [
        {
          ...shown(chat),
          count: numberOf(row.count),
          sent_by_me: numberOf(row.mine),
          last: iso(numberOf(row.ms)),
        },
      ];
    });
  return { chats: counted.slice(0, limit), more: counted.length > limit };
}

const shown = (chat: Chat) => ({
  chat_id: chat.chatId,
  name: chat.name,
  group: chat.group,
  people: chat.people,
});
