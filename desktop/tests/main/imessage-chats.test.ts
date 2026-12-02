// The user's conversations in Messages: listed newest first, found by a name's words or by a
// person in them, and counted over a window (tapbacks and group events left out), as Grok Bot's
// FindIMessageChats and IMessageActivity give them.
import { DatabaseSync } from "node:sqlite";
import { beforeEach, describe, expect, it } from "vitest";
import { imessages } from "../../src/main/imessage/messages";
import { addRows, chatDbFixture, NOW, PRIYA, SAM } from "./chat-db-fixture";

let path: string;

beforeEach(() => {
  path = chatDbFixture();
});

const reader = () =>
  imessages({ open: () => new DatabaseSync(path, { readOnly: true }), now: () => NOW });

describe("listing conversations", () => {
  it("lists every conversation, the newest first, with when its last text came", async () => {
    const { chats, more } = await reader()["imessage.chats"]({
      name: null,
      person: null,
      limit: 10,
    });

    expect(chats.map((chat) => [chat.chat_id, chat.name, chat.last])).toEqual([
      ["44", `${PRIYA}, ${SAM}`, "2026-10-09T11:00:00.000Z"],
      ["43", "Acme deal", "2026-10-09T10:05:00.000Z"],
      ["42", PRIYA, "2026-10-09T09:01:00.000Z"],
    ]);
    expect(chats[1]).toMatchObject({ group: true, people: [PRIYA, SAM], service: "iMessage" });
    expect(more).toBe(false);
  });

  it("finds a group by words of its name in any case, or every conversation a person is in", async () => {
    const byName = await reader()["imessage.chats"]({ name: "acme", person: null, limit: 10 });
    const byPerson = await reader()["imessage.chats"]({
      name: null,
      person: "(555) 123-4567",
      limit: 2,
    });

    expect(byName.chats.map((chat) => chat.chat_id)).toEqual(["43"]);
    expect(byPerson.chats.map((chat) => chat.chat_id)).toEqual(["44", "43"]);
    expect(byPerson.more).toBe(true);
  });
});

describe("activity", () => {
  it("counts each conversation's texts in the window, tapbacks and events left out", async () => {
    addRows(path, [
      { id: 80, chat: 42, at: "2026-10-09T12:00:00Z", text: "One more" },
      { id: 81, chat: 42, at: "2026-10-09T12:01:00Z", fromMe: true, text: "Sure" },
      { id: 82, chat: 42, at: "2026-10-09T12:02:00Z", reaction: { type: 2000, on: "p:0/G80" } },
      { id: 83, chat: 43, at: "2026-10-09T12:03:00Z", event: { itemType: 2, title: "X" } },
    ]);

    const { chats } = await reader()["imessage.activity"]({
      after: "2026-10-09T00:00:00Z",
      before: null,
      limit: 10,
    });

    expect(chats.map((chat) => [chat.chat_id, chat.count, chat.sent_by_me, chat.last])).toEqual([
      ["42", 3, 1, "2026-10-09T12:01:00.000Z"],
      ["44", 1, 0, "2026-10-09T11:00:00.000Z"],
      ["43", 1, 0, "2026-10-09T10:00:00.000Z"],
    ]);
    expect(chats[0]).toMatchObject({ name: PRIYA, group: false, people: [PRIYA] });
  });
});
