// Memory in words (old Atlas tests/knowledge_memory.test.ts, the pure half): the sections in order,
// where a line came from, why a line left Facts, Facts' rewrite, a learned line's
// cite, where a heard line was heard and from whom, and where this week starts.
import { describe, expect, it } from "vitest";
import type { LearnedLine } from "../../src/renderer/api/memory";
import { NO_FILES } from "./fake-memory";
import {
  citeOf,
  droppedWhy,
  heardCite,
  learnedCite,
  learnedFrom,
  rewriteWords,
  SECTIONS,
  thisWeek,
  weekStart,
} from "../../src/renderer/app/memory/memory-words";

describe("the sections Memory draws", () => {
  it("USER.md's, then MEMORY.md's, then Your voice and Recently learned, in order", () => {
    expect(SECTIONS.map((s) => s.name)).toEqual([
      "About you",
      "Context",
      "Facts",
      "How you sell",
      "Preferences",
      "Your voice",
      "Recently learned",
      "Archived memory",
    ]);
  });
});

describe("where a line came from, in the prototype's words", () => {
  const now = new Date(2026, 8, 27, 10, 0);
  const sep10 = new Date(2026, 8, 10, 9, 0).toISOString();

  it("says who told it or which chat wrote it, with the day; nothing when unknown", () => {
    expect(citeOf({ kind: "told" }, sep10, now, "Mac")).toBe("you told Atlas, Sep 10");
    expect(citeOf({ kind: "corrected" }, now.toISOString(), now, "Mac")).toBe(
      "you corrected it, today",
    );
    expect(citeOf({ kind: "chat", title: "Book Ola" }, sep10, now, "Mac")).toBe(
      "your ask “Book Ola”, Sep 10",
    );
    expect(citeOf({ kind: "chat", title: null }, undefined, now, "Mac")).toBe(
      "a conversation with you",
    );
    expect(citeOf(undefined, sep10, now, "Mac")).toBeNull();
  });

  it("says why a line was dropped", () => {
    expect(
      droppedWhy({ text: "x", shown: "x", why: "corrected", at: sep10, toShown: "y" }, now),
    ).toBe("you corrected it, Sep 10; it reads “y” now");
    expect(droppedWhy({ text: "x", shown: "x", why: "forgotten", at: sep10 }, now)).toBe(
      "you took it off, Sep 10",
    );
  });

  it("says when Atlas itself changed a line, never that the rep did", () => {
    expect(
      droppedWhy({ text: "x", shown: "x", why: "updated", at: sep10, toShown: "y" }, now),
    ).toBe("Atlas updated it, Sep 10; it reads “y” now");
    expect(droppedWhy({ text: "x", shown: "x", why: "removed", at: sep10 }, now)).toBe(
      "Atlas let it go, Sep 10",
    );
    expect(droppedWhy({ text: "x", shown: "x", why: "archived", at: sep10 }, now)).toBe(
      "Atlas moved it to Archived memory to make room, Sep 10; search still finds it",
    );
  });
});

describe("the prototype's header and cites", () => {
  const now = new Date(2026, 8, 27, 10, 0);
  const at = (d: number, h = 7) => new Date(2026, 8, d, h, 0).toISOString();

  it("Facts says when the memory upkeep last looked and when it looks again", () => {
    const clock = (d: number, h: number, m = 0) => new Date(2026, 8, d, h, m).toISOString();
    const hourly = { rewrittenAt: clock(27, 9, 30), nextAt: clock(27, 10, 30) };
    expect(rewriteWords(hourly, now)).toBe("Rewritten 9:30 am · next 10:30 am");
    expect(rewriteWords({ rewrittenAt: clock(26, 23, 30), nextAt: clock(27, 0, 30) }, now)).toBe(
      "Rewritten 11:30 pm yesterday",
    );
    expect(rewriteWords({ rewrittenAt: at(21), nextAt: clock(28, 0, 30) }, now)).toBe(
      "Rewritten 7:00 am Mon Sep 21 · next 12:30 am Mon Sep 28",
    );
    expect(rewriteWords({ ...hourly, rewrittenAt: null }, now)).toBe("");
  });

  it("a learned line cites what it read, its time and its day; else the reader that learned it", () => {
    const line: LearnedLine = {
      key: "k",
      text: "Keel wants a 24 t lane.",
      shown: "Keel wants a 24 t lane.",
      file: "business",
      source: { kind: "chat", title: "Keel pricing" },
      at: new Date(2026, 8, 27, 9, 58).toISOString(),
    };
    expect(learnedCite(line, now, "Mac")).toBe("your ask “Keel pricing”, 9:58 am · Today");
    expect(learnedCite({ ...line, source: null, reader: "a routine" }, now, "Mac")).toBe(
      "a routine, 9:58 am · Today",
    );
    expect(learnedCite({ ...line, source: { kind: "told" } }, now, "Mac")).toBe(
      "you told Atlas, 9:58 am · Today",
    );
    expect(learnedCite({ ...line, source: { kind: "corrected" } }, now, "Mac")).toBe(
      "you corrected it, 9:58 am · Today",
    );
  });

  it("says who a heard line came from, where and when", () => {
    const now = new Date(2026, 9, 9, 9, 30);
    const heard = {
      key: "lrn_1",
      text: "Promoted to VP of Sales.",
      shown: "Promoted to VP of Sales.",
      file: "about" as const,
      said: "Congrats on being promoted to VP of Sales!",
      heardIn: "email" as const,
      heardFrom: "Dana (dana@globex.com)",
      at: new Date(2026, 9, 9, 8, 0).toISOString(),
    };
    expect(heardCite(heard, now, "Mac")).toBe(
      "heard from Dana (dana@globex.com) in an email, today",
    );
    expect(heardCite({ ...heard, heardIn: "atlas_work", heardFrom: null }, now, "Mac")).toBe(
      "heard in Atlas's own work, today",
    );
    expect(heardCite({ ...heard, heardIn: "mac_files", heardFrom: null }, now, "Mac")).toBe(
      "heard in your files on this Mac, today",
    );
    // Off a Mac the engine reads the files itself, on a computer or a PC.
    expect(heardCite({ ...heard, heardIn: "mac_files", heardFrom: null }, now, "computer")).toBe(
      "heard in your files on this computer, today",
    );
    expect(heardCite({ ...heard, heardIn: "mac_files", heardFrom: null }, now, "PC")).toBe(
      "heard in your files on this PC, today",
    );
  });

  it("says a line from the user's own email is their email, to whom and on what", () => {
    const now = new Date(2026, 9, 31, 10, 0);
    const sent = new Date(2026, 9, 31, 6, 15).toISOString();
    const email = {
      kind: "email" as const,
      title: "Re: Pricing",
      to: "Priya Shah",
    };
    expect(citeOf(email, sent, now, "Mac")).toBe("your email to Priya Shah “Re: Pricing”, today");
    const line: LearnedLine = {
      key: "k",
      text: "Pricing is $50 a seat",
      shown: "Pricing is $50 a seat",
      file: "business",
      at: sent,
    };
    expect(learnedCite({ ...line, source: email }, now, "Mac")).toBe(
      "your email to Priya Shah “Re: Pricing”, 6:15 am · Today",
    );
    expect(citeOf({ kind: "email", title: null, to: null }, sent, now, "Mac")).toBe(
      "your email, today",
    );
  });

  it("says a line from the user's own Slack message is theirs, in which channel or to whom", () => {
    const now = new Date(2026, 9, 31, 10, 0);
    const wrote = new Date(2026, 9, 31, 6, 15).toISOString();
    const inDeals = { kind: "slack" as const, channel: "#deals", to: null };
    expect(citeOf(inDeals, wrote, now, "Mac")).toBe("your Slack message in #deals, today");
    const line: LearnedLine = {
      key: "k",
      text: "Billing is annual only",
      shown: "Billing is annual only",
      file: "business",
      at: wrote,
    };
    expect(learnedCite({ ...line, source: inDeals }, now, "Mac")).toBe(
      "your Slack message in #deals, 6:15 am · Today",
    );
    expect(citeOf({ kind: "slack", channel: null, to: "Priya Rao" }, wrote, now, "Mac")).toBe(
      "your Slack message to Priya Rao, today",
    );
    expect(citeOf({ kind: "slack", channel: null, to: null }, wrote, now, "Mac")).toBe(
      "your Slack message, today",
    );
  });

  it("says a line from what the user wrote on their computer (a Glance) came from there, in which app and window", () => {
    const now = new Date(2026, 9, 31, 10, 0);
    const wrote = new Date(2026, 9, 31, 20, 0).toISOString();
    const inWhatsApp = {
      kind: "glance" as const,
      channel: "WhatsApp",
      title: "Dana Reyes",
    };
    expect(citeOf(inWhatsApp, wrote, now, "Mac")).toBe(
      "what you wrote on your Mac in WhatsApp “Dana Reyes”, today",
    );
    const line: LearnedLine = {
      key: "k",
      text: "Only sells annual contracts",
      shown: "Only sells annual contracts",
      file: "business",
      at: wrote,
    };
    expect(learnedCite({ ...line, source: inWhatsApp }, now, "Mac")).toBe(
      "what you wrote on your Mac in WhatsApp “Dana Reyes”, 8:00 pm · Today",
    );
    expect(citeOf({ kind: "glance", channel: null, title: null }, wrote, now, "Mac")).toBe(
      "what you wrote on your Mac, today",
    );
    expect(citeOf(inWhatsApp, wrote, now, "PC")).toBe(
      "what you wrote on your PC in WhatsApp “Dana Reyes”, today",
    );
    expect(citeOf(inWhatsApp, wrote, now, "computer")).toBe(
      "what you wrote on your computer in WhatsApp “Dana Reyes”, today",
    );
  });

  it("says a line the user kept from what Atlas heard is theirs to have kept", () => {
    expect(citeOf({ kind: "kept" }, null, new Date(), "Mac")).toBe("you kept what Atlas heard");
  });

  it("this week starts Monday at midnight, local", () => {
    const sun = new Date(2026, 8, 27, 10, 0); // Sunday Sep 27
    expect(new Date(weekStart(sun)).getDay()).toBe(1);
    expect(new Date(weekStart(sun)).getDate()).toBe(21);
    const line = (text: string, at: Date): LearnedLine => ({
      key: text,
      text,
      shown: text,
      file: null,
      at: at.toISOString(),
    });
    const lines = [
      line("Monday.", new Date(2026, 8, 21, 0, 5)),
      line("Last Sunday.", new Date(2026, 8, 20, 23, 55)),
    ];
    const files = { ...NO_FILES, learned: { lines, heard: [] } };
    expect(thisWeek(files, sun).map((l) => l.text)).toEqual(["Monday."]);
  });

  it("a voice learned this week is new this week with what Atlas learned, newest first", () => {
    const sun = new Date(2026, 8, 27, 10, 0); // Sunday Sep 27
    const files = {
      ...NO_FILES,
      voice: {
        learned: [],
        said: [],
        readFrom: null,
        readOn: null,
        lines: ["Opens with “Hey”."],
        learnedAt: new Date(2026, 8, 26, 19, 34).toISOString(),
      },
      learned: {
        lines: [
          {
            key: "l-1",
            text: "Covers the Nordics.",
            shown: "Covers the Nordics.",
            file: "about" as const,
            at: new Date(2026, 8, 22, 9, 0).toISOString(),
          },
        ],
        heard: [],
      },
    };
    const week = thisWeek(files, sun);
    expect(week.map((l) => [l.text, l.section])).toEqual([
      ["Opens with “Hey”.", "voice"],
      ["Covers the Nordics.", "learned"],
    ]);
    expect(week.map((line) => learnedFrom(line, "Mac"))[0]).toBe("your sent mail");
    const lastWeek = {
      ...files.voice,
      learnedAt: new Date(2026, 8, 18, 9, 0).toISOString(),
    };
    expect(thisWeek({ ...files, voice: lastWeek }, sun).map((l) => l.section)).toEqual(["learned"]);
  });
});
