// What each page's ask knows (old Atlas apps/desktop/src/renderer/views/atlas/page-asks.ts).
import { describe, expect, it } from "vitest";
import type { DocSummary, OpenDocument, ReaderSection } from "../../src/renderer/api/documents";
import type { MeetingRecord } from "../../src/renderer/api/meeting";
import { documentAsk, meetingAsk, rolodexPageAsk } from "../../src/renderer/app/page-ask/page-asks";

const doc = (kind: DocSummary["kind"], sections: ReaderSection[] = []): OpenDocument => ({
  document: {
    id: "d",
    kind,
    title: "Acme check-in",
    line: "Priya wants the price in writing.",
    at: "2026-10-09T09:00:00Z",
    forDate: "2026-10-09",
    readAt: null,
  },
  sections,
});
describe("a document's ask", () => {
  it("grounds the answer in what the page shows, each line once", () => {
    const open = doc("morning", [
      { key: "lead", label: "Top priority", lines: ["Call Acme.", "Call Acme."] },
      { key: "body", label: "The brief", md: "**Acme** first.\n\nThen Globex." },
    ]);
    expect(documentAsk(open).page).toEqual({
      kind: "document",
      title: "Acme check-in",
      lines: [
        "Priya wants the price in writing.",
        "Top priority",
        "Call Acme.",
        "The brief",
        "**Acme** first.",
        "Then Globex.",
      ],
      subject: { kind: "document", id: "d" },
    });
  });
});

describe("a file document's ask", () => {
  it("grounds the answer in the file's words, which its sections don't hold", () => {
    const words =
      "# Weekly pipeline check\n\nHarbor & Pine: the quote is overdue.\nNovaterra: first call.";
    expect(documentAsk(doc("routine"), words).page.lines).toEqual([
      "Priya wants the price in writing.",
      "# Weekly pipeline check",
      "Harbor & Pine: the quote is overdue.",
      "Novaterra: first call.",
    ]);
  });
});

describe("the Documents list's ask", () => {});

describe("the Calendar's ask", () => {});

describe("a Rolodex page's ask", () => {
  it("is Fix on the page, and shows Atlas the page's own lines", () => {
    const ask = rolodexPageAsk({
      path: "people/dana-kim.md",
      name: "Dana Kim",
      short: "Dana",
      role: "Head of Operations, Keel Marine",
      body: ["## Where things stand", "", "Renewal terms asked for in writing."],
    });
    expect(ask.page.kind).toBe("rolodex");
    expect(ask.page.subject).toEqual({ kind: "rolodex", id: "people/dana-kim.md" });
    expect(ask.page.lines).toEqual([
      "Head of Operations, Keel Marine",
      "## Where things stand",
      "Renewal terms asked for in writing.",
    ]);
    expect(ask.placeholder).toBe("Ask about Dana, or fix this page");
    expect(ask.asks).toBeUndefined();
    expect(ask.cue).toBe("Fix Dana's page");
    expect(ask.seen).toBe("ask for a fix");
  });

  it("shows no words for a page that holds only its name and the line every page carries", () => {
    const ask = rolodexPageAsk({
      path: "people/nadia-quill.md",
      name: "Nadia Quill",
      short: "Nadia",
      role: null,
      body: ["", "# Nadia Quill", "", "Uncertainties: none.", ""],
    });
    expect(ask.page.lines).toEqual([]);
  });
});

describe("a meeting's ask", () => {
  const record = (read: boolean): MeetingRecord => ({
    id: "r1",
    title: null,
    startedAt: 0,
    endedAt: 0,
    summary: "Priya takes it to the board.",
    decisions: [],
    risks: [],
    yours: [],
    unconfirmed: [],
    theirs: [],
    unbacked: [],
    visuals: [],
    turns: [],
    review: { read },
  });
  const ask = (over: boolean, read: boolean) =>
    meetingAsk({
      id: "m-acme",
      title: "Acme renewal",
      when: "Today",
      over,
      who: ["Priya Shah"],
      record: record(read),
      note: false,
    });

  it("asks Atlas about the meeting by its id, before the call and once its write-up is read", () => {
    expect(ask(true, true).asks).toBeUndefined();
    expect(ask(false, false).asks).toBeUndefined();
    expect(ask(true, true).page.subject).toEqual({ kind: "meeting", id: "m-acme" });
    expect(ask(true, true).page.lines).toContain("With Priya Shah");
  });

  it("suggests nothing after the call until its write-up is read, nor when its reading failed", () => {
    expect(ask(true, false).asks).toEqual([]);
  });
});
