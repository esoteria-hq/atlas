// What each page's ask knows (old Atlas apps/desktop/src/renderer/views/atlas/page-asks.ts): the
// box's words and what the page shows, which grounds both its answers and what Atlas suggests
// asking there; no page carries suggestions of its own but a meeting's read write-up.
import { describe, expect, it } from "vitest";
import type { DocSummary, OpenDocument, ReaderSection } from "../../src/renderer/api/documents";
import type { MeetingRecord } from "../../src/renderer/api/meeting";
import {
  calendarAsk,
  documentAsk,
  documentsListAsk,
  meetingAsk,
  rolodexPageAsk,
} from "../../src/renderer/app/page-ask/page-asks";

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
  it("is about this brief, write-up or report, in the box's own words", () => {
    expect(documentAsk(doc("morning")).placeholder).toBe("Ask about this brief");
    expect(documentAsk(doc("post")).placeholder).toBe("Ask about this write-up");
    expect(documentAsk(doc("routine")).source).toEqual({ icon: "doc", label: "This report" });
  });

  it("carries no suggestions of its own: Atlas suggests from what it shows", () => {
    expect(documentAsk(doc("pre")).asks).toBeUndefined();
    expect(documentAsk(doc("post")).asks).toBeUndefined();
  });

  it("names the document by its id, as the one thing the page is", () => {
    expect(documentAsk(doc("post")).page.subject).toEqual({ kind: "document", id: "d" });
  });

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
    // Live 2026-11-18 the Weekly pipeline check report sent only its line under the title.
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

describe("the Documents list's ask", () => {
  it("shows Atlas what is unread, and every document's title", () => {
    const list = (unread: number) => ({
      documents: [],
      today: "2026-10-09",
      counts: { today: 0, unread },
    });
    expect(documentsListAsk(list(2)).page.lines).toEqual(["Unread: 2"]);
    expect(documentsListAsk(list(0)).page.lines).toEqual([]);
    // A list is no one thing: Atlas finds the people its lines name.
    expect(documentsListAsk(list(2)).page.subject).toBeUndefined();
  });
});

describe("the Calendar's ask", () => {
  const month = (o: { today?: string[]; next?: string | null; connected?: boolean }) =>
    calendarAsk({
      month: "October 2026",
      today: o.today ?? [],
      next: o.next ?? null,
      connected: o.connected ?? true,
    });

  it("shows Atlas today and the next call", () => {
    const ask = month({ today: ["2:30 Globex renewal call"], next: "Globex renewal call" });
    expect(ask.page.lines).toEqual([
      "Today: 2:30 Globex renewal call",
      "Next: Globex renewal call",
    ]);
    expect(ask.placeholder).toBe("Ask about your calendar");
    expect(month({}).page.lines).toEqual(["Nothing on today"]);
  });

  it("says when no calendar is connected", () => {
    expect(month({ connected: false }).page.lines).toEqual(["No calendar connected"]);
  });
});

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
    // Atlas looks the page up by its path for what it knows about them.
    expect(ask.page.subject).toEqual({ kind: "rolodex", id: "people/dana-kim.md" });
    expect(ask.page.lines).toEqual([
      "Head of Operations, Keel Marine",
      "## Where things stand",
      "Renewal terms asked for in writing.",
    ]);
    expect(ask.placeholder).toBe("Ask about Dana, or fix this page");
    expect(ask.asks).toBeUndefined();
    // The line's cue keeps the one grammar: "Hold ⌥ Space and ask for a fix", not "and fix ...".
    expect(ask.cue).toBe("Fix Dana's page");
    expect(ask.seen).toBe("ask for a fix");
  });

  it("shows no words for a page that holds only its name and the line every page carries", () => {
    // Live 2026-11-18 such a page was sent and suggested "Look up Nadia Quill" from nothing.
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
    turns: [],
    read,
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
