// iMessage on this Mac, read from Messages' own database at the moment the engine asks: texts found
// by words, person and time, a conversation a page at a time, SMS like iMessage, reactions and
// system rows left out, and a database Atlas can't open read as missing Full Disk Access.
import { DatabaseSync } from "node:sqlite";
import { beforeEach, describe, expect, it } from "vitest";
import { DeviceRefused } from "../../src/main/device/asks";
import { imessages, messagesAccess, sameHandle } from "../../src/main/imessage/messages";
import { addRows, addTexts, chatDbFixture, NOW, PRIYA, SAM } from "./chat-db-fixture";
import { archivedText } from "./typedstream-writer";

let path: string;

beforeEach(() => {
  path = chatDbFixture();
});

const reader = () =>
  imessages({ open: () => new DatabaseSync(path, { readOnly: true }), now: () => NOW });

describe("searching texts", () => {
  it("finds texts holding every word, in text or attributedBody, newest first, all history", async () => {
    const found = await reader()["imessage.search"]({
      query: "thursday",
      person: null,
      after: null,
      before: null,
      limit: 20,
    });

    expect(found.messages.map((m) => m.text)).toEqual([
      "Pricing for Thursday attached",
      "Thursday 3pm works",
      "Can we meet Thursday?",
      "Old Thursday news",
    ]);
    expect(found.messages[1]).toEqual({
      chat_id: "42",
      chat: PRIYA,
      group: false,
      sender: PRIYA,
      from_me: false,
      sent: "2026-10-09T09:00:00.000Z",
      service: "SMS",
      text: "Thursday 3pm works",
    });
    expect(found.messages[0]).toMatchObject({ chat: "Acme deal", group: true, sender: SAM });
    expect(found.messages[2]).toMatchObject({ sender: "me", from_me: true });
    expect(found.more).toBe(false);
    // The whole history: back to the first text there is.
    expect(found.searched_from).toBe("2026-06-01T09:00:00.000Z");
  });

  it("reads on a page at a time from the cursor, none twice", async () => {
    addTexts(
      path,
      [1, 2, 3, 4, 5].map((n) => ({
        id: 100 + n,
        chat: 42,
        text: `Invoice ${n} is due`,
        at: `2026-09-0${n}T09:00:00Z`,
      })),
    );
    const page = (cursor: string | null) =>
      reader()["imessage.search"]({
        query: "invoice due",
        person: null,
        after: null,
        before: null,
        limit: 2,
        cursor,
        full: true,
      });

    const first = await page(null);
    const second = await page(first.next_cursor ?? null);
    const third = await page(second.next_cursor ?? null);

    expect([first, second, third].map((found) => found.messages.map((m) => m.text))).toEqual([
      ["Invoice 5 is due", "Invoice 4 is due"],
      ["Invoice 3 is due", "Invoice 2 is due"],
      ["Invoice 1 is due"],
    ]);
    expect([first.more, second.more, third.more]).toEqual([true, true, false]);
    expect(third.next_cursor ?? null).toBeNull();
  });

  it("stops after looking through its most texts and gives the cursor to go on", async () => {
    const capped = imessages({
      open: () => new DatabaseSync(path, { readOnly: true }),
      now: () => NOW,
      scanRows: 2,
    });

    const found = await capped["imessage.search"]({
      query: null,
      person: "nobody@example.com",
      after: null,
      before: null,
      limit: 20,
      full: true,
    });

    expect(found.messages).toEqual([]);
    expect(found.more).toBe(true);
    expect(found.next_cursor).toBeTruthy();
  });

  it("finds a word with either apostrophe or quotes, as Messages writes curly ones", async () => {
    addTexts(path, [
      { id: 8, chat: 42, text: "Don’t forget the “pilot” deck", at: "2026-10-09T08:00:00Z" },
      { id: 9, chat: 42, text: "I'll send it", at: "2026-10-09T08:10:00Z", fromMe: true },
    ]);
    const search = (query: string) =>
      reader()["imessage.search"]({ query, person: null, after: null, before: null, limit: 20 });

    const straight = await search(`don't "pilot"`);
    const curly = await search("I’ll");

    expect(straight.messages.map((m) => m.text)).toEqual(["Don’t forget the “pilot” deck"]);
    expect(curly.messages.map((m) => m.text)).toEqual(["I'll send it"]);
  });

  it("matches a person however their number is written, and keeps to the time asked", async () => {
    const found = await reader()["imessage.search"]({
      query: null,
      person: "+1 (555) 123-4567",
      after: "2026-01-01T00:00:00+00:00",
      before: "2026-10-09T09:30:00+00:00",
      limit: 2,
    });

    expect(found.messages.map((m) => m.text)).toEqual([
      "Thursday 3pm works",
      "Can we meet Thursday?",
    ]);
    expect(found.more).toBe(true);
    expect(found.searched_from).toBe("2026-01-01T00:00:00.000Z");
  });
});

describe("one person's handle", () => {
  it("is one person however their number is written", () => {
    expect(sameHandle("+15551234567", "+1 (555) 123-4567")).toBe(true);
    expect(sameHandle("+15551234567", "(555) 123-4567")).toBe(true);
    expect(sameHandle("Sam@Acme.com", "sam@acme.com")).toBe(true);
  });

  it("never matches a number in another country that ends in the same ten digits", () => {
    // Mexico City and New Jersey: +52 55 1234 5678 and +1 551-234-5678.
    expect(sameHandle("+15512345678", "+52 55 1234 5678")).toBe(false);
    expect(sameHandle("+525512345678", "+1 551 234 5678")).toBe(false);
  });
});

describe("reading a conversation", () => {
  it("reads a group by its id, named by Messages or by its people, newest first", async () => {
    const read = await reader()["imessage.read"]({
      chat_id: "44",
      person: null,
      before: null,
      limit: 30,
      cursor: null,
    });

    expect(read.conversation).toEqual({
      chat_id: "44",
      name: `${PRIYA}, ${SAM}`,
      group: true,
      people: [PRIYA, SAM],
      service: "iMessage",
    });
    expect(read.messages.map((m) => m.text)).toEqual(["Hello all"]);
    expect(read.more).toBe(false);
  });

  it("says the service a conversation goes over, iMessage for one Messages names otherwise", async () => {
    const db = new DatabaseSync(path);
    db.exec("UPDATE chat SET service_name = 'RCS' WHERE ROWID = 42");
    db.exec("UPDATE chat SET service_name = 'SomethingNew' WHERE ROWID = 43");
    db.exec("UPDATE chat SET service_name = NULL WHERE ROWID = 44");
    db.close();
    const serviceOf = async (chat_id: string) =>
      (
        await reader()["imessage.read"]({
          chat_id,
          person: null,
          before: null,
          limit: 1,
          cursor: null,
        })
      ).conversation.service;

    expect(await serviceOf("42")).toBe("RCS");
    expect(await serviceOf("43")).toBe("iMessage");
    expect(await serviceOf("44")).toBe("iMessage");
  });

  it("finds the rep's one-to-one with a person, and reads on from before a time", async () => {
    const first = await reader()["imessage.read"]({
      chat_id: null,
      person: PRIYA,
      before: null,
      limit: 1,
      cursor: null,
    });
    const next = await reader()["imessage.read"]({
      chat_id: null,
      person: PRIYA,
      before: first.messages[0]?.sent ?? null,
      limit: 5,
      cursor: null,
    });

    expect(first.conversation.chat_id).toBe("42");
    expect(first.messages.map((m) => m.text)).toEqual(["Thursday 3pm works"]);
    expect(first.more).toBe(true);
    expect(next.messages.map((m) => m.text)).toEqual([
      "Can we meet Thursday?",
      "Old Thursday news",
    ]);
  });

  it("reads on from exactly the oldest text shown, none of its minute or second skipped", async () => {
    addTexts(path, [
      { id: 8, chat: 42, text: "Early in the minute", at: "2026-10-09T08:30:10Z" },
      { id: 9, chat: 42, text: "Same second, first", at: "2026-10-09T08:30:40Z" },
      { id: 10, chat: 42, text: "Same second, second", at: "2026-10-09T08:30:40Z", fromMe: true },
    ]);
    const asked = { chat_id: "42", person: null, before: null, limit: 2 };

    const first = await reader()["imessage.read"]({ ...asked, cursor: null });
    const next = await reader()["imessage.read"]({ ...asked, limit: 5, cursor: first.next_cursor });

    expect(first.messages.map((m) => m.text)).toEqual([
      "Thursday 3pm works",
      "Same second, second",
    ]);
    expect(first.more).toBe(true);
    expect(next.messages.map((m) => m.text)).toEqual([
      "Same second, first",
      "Early in the minute",
      "Can we meet Thursday?",
      "Old Thursday news",
    ]);
    expect(next.next_cursor).toBeNull();
  });

  it("refuses a cursor Messages didn't give", async () => {
    await expect(
      reader()["imessage.read"]({
        chat_id: "42",
        person: null,
        before: null,
        limit: 5,
        cursor: "page-2",
      }),
    ).rejects.toMatchObject({ code: "bad_request" });
  });

  it("with two one-to-ones with a person (SMS and iMessage), reads the one used last", async () => {
    const db = new DatabaseSync(path);
    db.exec(`
      INSERT INTO chat VALUES (45, 'SMS;-;${PRIYA}', '${PRIYA}', '', 'SMS');
      INSERT INTO chat_handle_join VALUES (45, 1);
      INSERT INTO message (ROWID, text, handle_id, is_from_me, date, service)
        VALUES (8, 'Running late', 1, 0, 813326400000000000, 'SMS');
      INSERT INTO chat_message_join VALUES (45, 8, 813326400000000000);
    `);
    db.close();

    const read = await reader()["imessage.read"]({
      chat_id: null,
      person: PRIYA,
      before: null,
      limit: 5,
      cursor: null,
    });

    expect(read.conversation.chat_id).toBe("45");
    expect(read.messages.map((m) => m.text)).toEqual(["Running late"]);
  });

  it("a conversation that isn't there is refused", async () => {
    await expect(
      reader()["imessage.read"]({
        chat_id: "999",
        person: null,
        before: null,
        limit: 5,
        cursor: null,
      }),
    ).rejects.toEqual(new DeviceRefused("not_found", "There's no such conversation in Messages."));
    await expect(
      reader()["imessage.read"]({
        chat_id: null,
        person: "+44 20 0000 0000",
        before: null,
        limit: 5,
        cursor: null,
      }),
    ).rejects.toEqual(
      new DeviceRefused("not_found", "There's no conversation with +44 20 0000 0000 in Messages."),
    );
  });
});

describe("Full Disk Access", () => {
  const refused = () => {
    throw Object.assign(new Error("unable to open database file"), { code: "ERR_SQLITE_ERROR" });
  };

  it("a database Atlas can't open means macOS hasn't let Atlas in", async () => {
    const blocked = imessages({ open: refused, now: () => NOW });

    await expect(
      blocked["imessage.search"]({ query: "a", person: null, after: null, before: null, limit: 1 }),
    ).rejects.toEqual(
      new DeviceRefused(
        "no_permission",
        "Atlas can't read Messages on this Mac yet. Turn on Atlas in System Settings," +
          " Privacy & Security, Full Disk Access, then reopen Atlas.",
      ),
    );
    expect(messagesAccess(refused)).toBe("needs_permission");
    expect(messagesAccess(() => new DatabaseSync(path, { readOnly: true }))).toBe("allowed");
  });
});

describe("stable observation identity", () => {
  it("distinguishes identical texts sent at the same time by their native message identities", async () => {
    addTexts(path, [
      { id: 90, chat: 42, text: "Approved", at: "2026-10-09T10:00:00Z" },
      { id: 91, chat: 42, text: "Approved", at: "2026-10-09T10:00:00Z" },
    ]);
    const read = await reader()["imessage.read"]({
      chat_id: "42",
      person: null,
      before: null,
      limit: 2,
      cursor: null,
      include_ids: true,
    });
    const identities = read.messages.map(
      (message) => (message as unknown as { message_id: string }).message_id,
    );
    expect(identities).toEqual(["91", "90"]);
  });
});

it("keeps the older engine's strict message result shape when identities were not requested", async () => {
  const read = await reader()["imessage.read"]({
    chat_id: "42",
    person: null,
    before: null,
    limit: 1,
    cursor: null,
  });
  expect(read.messages[0]).not.toHaveProperty("message_id");
});

describe("reading a conversation whole", () => {
  const read = (chat_id: string, full = true) =>
    reader()["imessage.read"]({
      chat_id,
      person: null,
      before: null,
      limit: 30,
      cursor: null,
      full,
    });

  it("folds tapbacks onto their texts, a taken-back one gone, and marks replies and edits", async () => {
    addRows(path, [
      { id: 20, chat: 42, at: "2026-10-09T12:00:00Z", text: "Pricing is 40k" },
      {
        id: 21,
        chat: 42,
        at: "2026-10-09T12:01:00Z",
        fromMe: true,
        reaction: { type: 2000, on: "p:0/G20" },
      },
      { id: 22, chat: 42, at: "2026-10-09T12:02:00Z", reaction: { type: 2001, on: "p:0/G20" } },
      { id: 23, chat: 42, at: "2026-10-09T12:03:00Z", reaction: { type: 3001, on: "p:0/G20" } },
      {
        id: 24,
        chat: 42,
        at: "2026-10-09T12:04:00Z",
        reaction: { type: 2006, on: "bp:G20", emoji: "🔥" },
      },
      {
        id: 25,
        chat: 42,
        at: "2026-10-09T12:05:00Z",
        fromMe: true,
        text: "Agreed",
        replyTo: "G20",
      },
      {
        id: 26,
        chat: 42,
        at: "2026-10-09T12:06:00Z",
        text: "Fixed the typo",
        edited: "2026-10-09T12:07:00Z",
      },
    ]);

    const { messages } = await read("42");

    const pricing = messages.find((m) => m.guid === "G20");
    expect(pricing?.reactions).toEqual([
      { kind: "love", sender: "me" },
      { kind: "emoji", emoji: "🔥", sender: PRIYA },
    ]);
    expect(messages.find((m) => m.guid === "G25")).toMatchObject({
      text: "Agreed",
      reply_to: "G20",
    });
    expect(messages.find((m) => m.guid === "G26")?.edited_at).toBe("2026-10-09T12:07:00.000Z");
    expect(messages.some((m) => m.guid === "G21" || m.guid === "G23")).toBe(false);
  });

  it("says a taken-back text was unsent, never that it held a file", async () => {
    addRows(path, [
      { id: 30, chat: 42, at: "2026-10-09T12:00:00Z", unsent: "2026-10-09T12:00:30Z" },
    ]);

    const unsent = (await read("42")).messages.find((m) => m.guid === "G30");

    expect(unsent).toMatchObject({ text: "[unsent]", unsent_at: "2026-10-09T12:00:30.000Z" });
  });

  it("shows a group's events as what happened, by whom", async () => {
    addRows(path, [
      {
        id: 40,
        chat: 43,
        at: "2026-10-09T13:00:00Z",
        handle: 2,
        event: { itemType: 2, title: "Acme renewal" },
      },
      {
        id: 41,
        chat: 43,
        at: "2026-10-09T13:01:00Z",
        fromMe: true,
        event: { itemType: 1, action: 0, other: 1 },
      },
      {
        id: 42,
        chat: 43,
        at: "2026-10-09T13:02:00Z",
        handle: 1,
        event: { itemType: 3, action: 0 },
      },
    ]);

    const events = (await read("43")).messages.filter((m) => m.event);

    expect(events.map((m) => [m.sender, m.text])).toEqual([
      [PRIYA, "left the conversation"],
      ["me", `added ${PRIYA}`],
      [SAM, "named the conversation “Acme renewal”"],
      ["me", "took the conversation's name off"],
    ]);
  });

  it("names the people a text mentions", async () => {
    addRows(path, [
      {
        id: 50,
        chat: 43,
        at: "2026-10-09T14:00:00Z",
        body: archivedText([
          { text: "Thanks ", attributes: { part: 0 } },
          { text: "Sam", attributes: { part: 0, mention: SAM } },
        ]),
      },
    ]);

    const mentioned = (await read("43")).messages.find((m) => m.guid === "G50");

    expect(mentioned).toMatchObject({ text: "Thanks Sam", mentions: [SAM] });
  });

  it("gives an engine that doesn't ask for it the shape it knows", async () => {
    addRows(path, [
      {
        id: 60,
        chat: 43,
        at: "2026-10-09T15:00:00Z",
        handle: 2,
        event: { itemType: 2, title: "X" },
      },
    ]);

    const { messages } = await read("43", false);

    expect(messages.some((m) => m.text.includes("named"))).toBe(false);
    for (const message of messages) {
      expect(Object.keys(message).sort()).toEqual(
        ["chat", "chat_id", "from_me", "group", "sender", "sent", "service", "text"].sort(),
      );
    }
  });
});
