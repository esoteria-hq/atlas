// Memory (old Atlas views/atlas/MemoryOverview.tsx, MemoryScreen.tsx, MemoryMore.tsx): the short
// overview of what Atlas keeps in mind (About you, What Atlas remembers), each line's source, Edit
// and Remove with Undo, Remember, Find and Show all; and the memory files section by section, line
// by line. Sections are in ⌘K,
// and a Trail record of something learned opens its section.
import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MemoryFiles, MemoryPoint } from "../../src/renderer/api/memory";
import { FakeMemory, NO_FILES } from "./fake-memory";
import { FakeTrail, unfoldTrail } from "./fake-trail";
import { openMainWindow, railTo, searchTo, statuses } from "./open-main-window";

/** Friday Oct 9 2026, 9:30 am. */
const NOW = new Date(2026, 9, 9, 9, 30);
const at = (day: number, hour = 9, minute = 0) =>
  new Date(2026, 9, day, hour, minute).toISOString();

const point = (over: Partial<MemoryPoint> & Pick<MemoryPoint, "id" | "text">): MemoryPoint => ({
  group: "you",
  kind: "about",
  ...over,
  shown: over.shown ?? over.text,
});
const NORDICS = point({
  id: "about:nordics",
  text: "Covers the Nordics.",
  shown: "Covers the Nordics.",
  source: { kind: "told" },
  at: at(8),
});
const FRIDAYS = point({
  id: "pref:fridays",
  text: "Ask before booking on Fridays.",
  kind: "preference",
  at: at(1),
});
const LANES = point({
  id: "business:lanes",
  text: "Whitfield Freight ships bulk cargo out of Rotterdam.",
  group: "remembered",
  kind: "business",
  source: { kind: "chat", title: "Whitfield's lanes" },
  at: at(1),
});
const WHO_BUYS = point({
  id: "selling:who_buys",
  text: "Who buys it: Importers' logistics leads",
  raw: "Importers' logistics leads",
  group: "remembered",
  kind: "selling",
});

const FILES: MemoryFiles = {
  ...NO_FILES,
  business: {
    lines: [{ text: LANES.text, shown: LANES.text, source: LANES.source, at: at(1) }],
    rewrittenAt: at(9, 9),
    nextAt: at(9, 10),
    dropped: [{ text: "Ships to Asia.", shown: "Ships to Asia.", why: "removed", at: at(5) }],
  },
  selling: [
    { key: "what_we_sell", value: "Bulk freight lanes", shown: "Bulk freight lanes" },
    { key: "who_buys", value: "", shown: "" },
  ],
  about: {
    lines: [{ text: NORDICS.text, shown: NORDICS.text, source: { kind: "told" }, at: at(8) }],
    used: 300,
    cap: 1375,
  },
  preferences: [{ text: FRIDAYS.text, shown: FRIDAYS.text }],
  voice: {
    lines: ["Writes warm, short emails."],
    learned: [],
    said: [],
    readFrom: 412,
    readOn: "2026-09-19",
    learnedAt: "2026-09-19T09:00:00.000Z",
  },
  learned: {
    lines: [
      {
        key: "l-priya",
        text: "Priya Shah decides Acme's renewals.",
        shown: "Priya Shah decides Acme's renewals.",
        file: "about",
        source: { kind: "chat", title: "Acme renewal" },
        at: at(8, 9, 58),
        said: "Priya's the one who signs off on renewals at Acme",
      },
    ],
    heard: [
      {
        key: "h-1",
        text: "Promoted to VP of Sales.",
        shown: "Promoted to VP of Sales.",
        file: "about",
        said: "Congrats on being promoted to VP of Sales!",
        heardIn: "email",
        heardFrom: "Dana (dana@globex.com)",
        at: at(9, 8),
      },
    ],
  },
};

function memory(points = [NORDICS, FRIDAYS, LANES, WHO_BUYS], files = FILES) {
  return new FakeMemory(points, files);
}

async function openMemory(fake = memory(), more = {}) {
  const page = await openMainWindow({ sources: { ...fake.sources, ...more } });
  await searchTo(page.user, "What Atlas knows");
  await screen.findByRole("heading", { level: 1, name: "What Atlas knows" });
  return page;
}

const panel = (name: string) => screen.getByRole("region", { name });
const rowOf = (text: string | RegExp) =>
  screen.getByRole("button", { name: text }).closest("li") as HTMLElement;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("the Memory overview", () => {
  it("keeps what Atlas has in mind short: you and how you work, and what it remembers", async () => {
    await openMemory();
    // R88: no intro sentence restating the title.
    expect(screen.queryByText(/keeps in mind about you/)).toBeNull();
    const you = await screen.findByRole("region", { name: "You and how you work" });
    expect(within(you).getByRole("button", { name: /^Covers the Nordics\./ })).toBeInTheDocument();
    // New this week is said in the line's source, and to a reader in its name.
    expect(within(you).getByText("New this week")).toBeInTheDocument();
    expect(
      within(you).getByRole("button", { name: /^Covers the Nordics\.\s?\(new this week\)$/ }),
    ).toBeInTheDocument();
    const remembered = panel("What Atlas remembers");
    expect(within(remembered).getAllByRole("listitem")).toHaveLength(2);
  });

  it("a line says where it came from, at rest", async () => {
    await openMemory();
    await screen.findByRole("button", { name: /^Covers the Nordics\./ });
    const line = rowOf(/^Covers the Nordics\.\s?\(new this week\)$/);
    // Its section of Everything Atlas knows is named, and where it came from.
    expect(within(line).getByText("About you")).toBeInTheDocument();
    expect(within(line).getByText("you told Atlas, yesterday")).toBeInTheDocument();
  });

  it("edits a memory where Atlas keeps it", async () => {
    const fake = memory();
    const { user } = await openMemory(fake);
    await user.click(await screen.findByRole("button", { name: "Edit: Covers the Nordics." }));
    const box = screen.getByRole("textbox", { name: "Edit About you" });
    await user.clear(box);
    await user.type(box, "Covers the Nordics and Benelux.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(fake.calls).toEqual(["edit about:nordics: Covers the Nordics and Benelux."]),
    );
    expect(await screen.findByText("Memory updated.")).toBeInTheDocument();
  });

  it("a change Atlas couldn't save keeps the words and says why", async () => {
    const fake = memory();
    fake.refuse.set("edit", "outside");
    const { user } = await openMemory(fake);
    await user.click(await screen.findByRole("button", { name: "Edit: Covers the Nordics." }));
    await user.type(screen.getByRole("textbox", { name: "Edit About you" }), " Still.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The memory file was changed outside Atlas. Your words are still here.",
    );
    expect(screen.getByRole("textbox", { name: "Edit About you" })).toHaveValue(
      "Covers the Nordics. Still.",
    );
  });

  it("removes a memory, struck in its place with Undo", async () => {
    const fake = memory();
    const { user } = await openMemory(fake);
    await user.click(await screen.findByRole("button", { name: "Remove: Covers the Nordics." }));
    expect(await screen.findByText("Removed. Undo puts it back.")).toBeInTheDocument();
    const you = panel("You and how you work");
    expect(within(you).getByText("Covers the Nordics.").tagName).toBe("S");
    await user.click(within(you).getByRole("button", { name: "Undo" }));
    expect(await screen.findByText("Memory restored.")).toBeInTheDocument();
    expect(fake.calls).toEqual(["remove about:nordics", "restore about:nordics"]);
  });

  // Verification 2026-11-07 (J1 case 11): after Remove then Undo, the hidden "Memory restored."
  // was still there at 0.5 s, 5.5 s and 13 s. Each change is said once, then goes as a toast does.
  it("says a change once, then clears it as a toast goes", async () => {
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"], shouldAdvanceTime: true });
    vi.setSystemTime(NOW);
    const { user } = await openMemory();
    await user.click(await screen.findByRole("button", { name: "Remove: Covers the Nordics." }));
    await user.click(within(panel("You and how you work")).getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(statuses()).toContain("Memory restored."));

    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(statuses().join(" ")).not.toContain("Memory restored.");
  });

  it("Your briefs: a note edited from its own words, and a switch forgotten with Undo but never edited", async () => {
    const note = point({
      id: "brief_note:n1",
      text: "Morning brief: Open with the weather.",
      raw: "Open with the weather.",
      group: "briefs",
      kind: "brief_note",
      source: { kind: "chat", title: "Mornings" },
      at: at(1),
    });
    const internal = point({
      id: "brief_meetings:pre",
      text: "Pre-meeting briefs: only meetings with someone outside your company",
      group: "briefs",
      kind: "brief_meetings",
    });
    const fake = memory([NORDICS, note, internal]);
    const { user } = await openMemory(fake);
    const briefs = await screen.findByRole("region", { name: "Your briefs" });
    expect(within(briefs).getAllByRole("listitem")).toHaveLength(2);

    await user.click(
      within(briefs).getByRole("button", { name: "Edit: Morning brief: Open with the weather." }),
    );
    const box = screen.getByRole("textbox", { name: "Edit Brief note" });
    expect(box).toHaveValue("Open with the weather.");
    await user.clear(box);
    await user.type(box, "Open with the weather in Mumbai.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(fake.calls).toEqual(["edit brief_note:n1: Open with the weather in Mumbai."]),
    );

    expect(within(briefs).queryByRole("button", { name: /^Edit: Pre-meeting briefs/ })).toBeNull();
    await user.click(within(briefs).getByRole("button", { name: /^Remove: Pre-meeting briefs/ }));
    await user.click(await within(panel("Your briefs")).findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(fake.calls).toEqual([
        "edit brief_note:n1: Open with the weather in Mumbai.",
        "remove brief_meetings:pre",
        "restore brief_meetings:pre",
      ]),
    );
  });

  it("remembers something in About you or in what Atlas remembers", async () => {
    const fake = memory();
    const { user } = await openMemory(fake);
    const box = await screen.findByRole("textbox", { name: "Tell Atlas something to remember" });
    await user.type(box, "Never email before 8 am");
    await user.click(screen.getByRole("button", { name: "Remember" }));
    expect(await screen.findByText("Remembered.")).toBeInTheDocument();
    // R88: no browser select; a menu key reads the chosen group.
    expect(screen.queryByRole("combobox")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Keep in: You and how you work" }));
    await user.click(await screen.findByRole("menuitem", { name: "What Atlas remembers" }));
    expect(screen.getByRole("button", { name: "Keep in: What Atlas remembers" })).toBeVisible();
    await user.type(box, "We price lanes in euros");
    await user.click(screen.getByRole("button", { name: "Remember" }));
    await waitFor(() =>
      expect(fake.calls).toEqual([
        "add about: Never email before 8 am",
        "add business: We price lanes in euros",
      ]),
    );
  });

  it("a question in the box is asked about Memory, not kept", async () => {
    const fake = memory();
    const answer = async () => ({ text: "You cover the Nordics.", looked: [] });
    const { user } = await openMemory(fake, { askAboutPage: answer });
    await user.type(
      await screen.findByRole("textbox", { name: "Tell Atlas something to remember" }),
      "What do you know about me?{Enter}",
    );
    expect(await screen.findByRole("region", { name: "Answers on this page" })).toHaveTextContent(
      "You cover the Nordics.",
    );
    expect(fake.calls).toEqual([]);
  });

  it("finds a memory by a word, and shows all of a long list", async () => {
    const many = Array.from({ length: 8 }, (_, i) =>
      point({ id: `about:${i}`, text: `Fact number ${i}.`, at: at(1) }),
    );
    const { user } = await openMemory(memory(many));
    const you = await screen.findByRole("region", { name: "You and how you work" });
    // The memory rows, the fold row (R99) aside.
    const lines = () =>
      within(you)
        .getAllByRole("listitem")
        .filter((item) => !item.hasAttribute("data-fold-row"));
    expect(lines()).toHaveLength(6);
    await user.click(within(you).getByRole("button", { name: "Show all 8" }));
    expect(lines()).toHaveLength(8);
    await user.type(screen.getByRole("textbox", { name: "Find a memory" }), "number 3");
    expect(lines()).toHaveLength(1);
    await user.clear(screen.getByRole("textbox", { name: "Find a memory" }));
    await user.type(screen.getByRole("textbox", { name: "Find a memory" }), "zebra");
    expect(within(you).getByText("No matching memories here.")).toBeInTheDocument();
  });

  it("says which parts Atlas couldn't read, and what it couldn't read at all", async () => {
    const fake = memory();
    fake.unavailable = ["Writing style"];
    const { user } = await openMemory(fake);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Couldn't read Writing style. These sections may be incomplete.",
    );
    fake.failing = true;
    // A minute later: a page opened again within seconds of its read isn't read again.
    vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + 60_000 });
    await railTo(user, "Home");
    await searchTo(user, "What Atlas knows");
    expect(await screen.findByRole("alert")).toHaveTextContent("Atlas couldn't read Memory.");
    vi.useRealTimers();
  });
  it("keeps the words typed to remember while the rep goes elsewhere", async () => {
    const { user } = await openMemory();
    await user.type(
      await screen.findByRole("textbox", { name: "Tell Atlas something to remember" }),
      "Never email before 8 am",
    );
    await railTo(user, "Home");
    await searchTo(user, "What Atlas knows");
    expect(
      await screen.findByRole("textbox", { name: "Tell Atlas something to remember" }),
    ).toHaveValue("Never email before 8 am");
  });

  it("an edit whose memory changed meanwhile stays open, with its words, to finish", async () => {
    const fake = memory();
    const changed = async () => {
      fake.points = fake.points.filter((p) => p.id !== NORDICS.id);
      throw new Error("changed");
    };
    const { user } = await openMemory(fake, { editMemory: changed });
    await user.click(await screen.findByRole("button", { name: "Edit: Covers the Nordics." }));
    await user.type(screen.getByRole("textbox", { name: "Edit About you" }), " And Benelux.");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Finish updating this memory")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Edit About you" })).toHaveValue(
      "Covers the Nordics. And Benelux.",
    );
  });

  it("an Atlas with nothing behind Memory is one line and the remember field (R102)", async () => {
    const { user } = await openMainWindow();
    await searchTo(user, "What Atlas knows");
    expect(await screen.findByText("Atlas hasn't learned anything yet.")).toBeInTheDocument();
    // No empty section is drawn, no search field before there is a memory to find.
    expect(screen.queryByText("Nothing yet.")).toBeNull();
    for (const name of ["You and how you work", "What Atlas remembers", "Your briefs"])
      expect(screen.queryByRole("region", { name })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Find a memory" })).toBeNull();
    // The remember field stays.
    expect(
      screen.getByRole("textbox", { name: "Tell Atlas something to remember" }),
    ).toBeInTheDocument();
  });

  it("one memory draws its section, the search field and no empty section (R102)", async () => {
    await openMemory();
    expect(
      await screen.findByRole("region", { name: "What Atlas remembers" }),
    ).toHaveAccessibleDescription(
      "Facts about your work and life will appear here as Atlas learns them.",
    );
    expect(screen.getByRole("textbox", { name: "Find a memory" })).toBeInTheDocument();
    expect(screen.queryByText("Nothing yet.")).toBeNull();
  });
});

describe("What Atlas knows, drawn by the same hand (R88)", () => {
  it("draws its groups as sections on the page: no box, no outline, no select, one field", async () => {
    await openMemory();
    const you = await screen.findByRole("region", { name: "You and how you work" });
    expect(you.className).not.toMatch(/shadow|rounded|bg-paper/);
    expect(
      within(you).getByRole("heading", { level: 2, name: "You and how you work" }),
    ).toHaveAttribute("data-section-label");
    expect(document.querySelectorAll("main select")).toHaveLength(0);
    // The one search field: its glass first.
    const field = screen.getByRole("textbox", { name: "Find a memory" }).closest("form");
    expect(field).toHaveAttribute("data-search-field");
    expect(field?.firstElementChild?.tagName.toLowerCase()).toBe("svg");
  });

  it("a section with two lines draws two rows and no Nothing yet", async () => {
    await openMemory();
    const remembered = await screen.findByRole("region", { name: "What Atlas remembers" });
    expect(within(remembered).getAllByRole("listitem")).toHaveLength(2);
    expect(within(remembered).queryByText("Nothing yet.")).toBeNull();
  });

  it("Remember is a ghost key while the field is empty and the page's one black key once it holds words", async () => {
    const { user } = await openMemory();
    const remember = await screen.findByRole("button", { name: "Remember" });
    expect(remember).toBeDisabled();
    expect(remember.className).toMatch(/btn-ghost/);
    expect(document.querySelectorAll("main .btn-primary")).toHaveLength(0);
    await user.type(screen.getByRole("textbox", { name: "Tell Atlas something to remember" }), "x");
    expect(remember.className).not.toMatch(/btn-ghost/);
    expect(document.querySelectorAll("main .btn-primary")).toHaveLength(1);
  });

  it("ArrowDown from rest lands on the first line, raised as a row", async () => {
    const { user } = await openMemory();
    await screen.findByRole("button", { name: /^Covers the Nordics\./ });
    (document.activeElement as HTMLElement | null)?.blur();
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toHaveAttribute("data-roving");
    expect(document.activeElement?.closest("section")).toHaveAccessibleName("You and how you work");
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toHaveAttribute("data-roving");
  });

  it("Everything Atlas knows is the one fold row, with its arrow, not an underlined link (R99)", async () => {
    await openMemory();
    const key = await screen.findByRole("button", { name: "Everything Atlas knows" });
    expect(key.className).not.toMatch(/underline/);
    expect(key).toHaveAttribute("data-roving");
    expect(key.closest("li")).toHaveAttribute("data-fold-row");
    expect(key.querySelector("div")).toHaveClass("min-h-11");
    expect(key).toHaveTextContent("→");
  });
});

describe("the memory files", () => {
  async function openFiles(fake = memory(), section = "Facts", more = {}) {
    const page = await openMemory(fake, more);
    await page.user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));
    await screen.findByRole("heading", { level: 1, name: "Everything Atlas knows" });
    if (section !== "About you") {
      await page.user.click(
        within(screen.getByRole("navigation", { name: "What Atlas knows, by section" })).getByRole(
          "button",
          {
            name: new RegExp(`^${section}`),
          },
        ),
      );
    }
    return { ...page, doc: () => screen.getByRole("article", { name: section }) };
  }

  it("lists every section with its count, and says what was learned this week", async () => {
    const { user } = await openFiles(memory(), "About you");
    const nav = screen.getByRole("navigation", { name: "What Atlas knows, by section" });
    expect(within(nav).getByRole("button", { name: /^About you/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("button", { name: /^About you/ })).toHaveTextContent("1");
    expect(
      screen.getByText(
        "Atlas learned 1 thing this week, most recently from your ask “Acme renewal”, yesterday 9:58 am.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "See them" }));
    const learned = screen.getByRole("article", { name: "Recently learned" });
    expect(
      within(learned).getByText("your ask “Acme renewal”, 9:58 am · Yesterday"),
    ).toBeInTheDocument();
    expect(
      within(learned).getByText("“Priya's the one who signs off on renewals at Acme”"),
    ).toBeInTheDocument();
  });

  it("Heard, not yet kept: who said it, and the user's Keep or Dismiss", async () => {
    const fake = memory();
    const { user } = await openFiles(fake, "About you");
    await user.click(screen.getByRole("button", { name: "See them" }));
    const heard = screen.getByRole("list", { name: "Heard, not yet kept" });
    expect(within(heard).getByText("Promoted to VP of Sales.")).toBeInTheDocument();
    expect(
      within(heard).getByText("heard from Dana (dana@globex.com) in an email, today"),
    ).toBeInTheDocument();
    expect(
      within(heard).getByText("“Congrats on being promoted to VP of Sales!”"),
    ).toBeInTheDocument();

    await user.click(within(heard).getByRole("button", { name: "Keep: Promoted to VP of Sales." }));

    await waitFor(() =>
      expect(statuses()).toContain("Kept. Atlas reads it at the start of every session."),
    );
    expect(fake.calls).toContain("keep h-1");
    await waitFor(() =>
      expect(screen.queryByRole("list", { name: "Heard, not yet kept" })).toBeNull(),
    );
  });

  it("Dismiss takes a heard line off the list", async () => {
    const fake = memory();
    const { user } = await openFiles(fake, "About you");
    await user.click(screen.getByRole("button", { name: "See them" }));
    const heard = screen.getByRole("list", { name: "Heard, not yet kept" });

    await user.click(
      within(heard).getByRole("button", { name: "Dismiss: Promoted to VP of Sales." }),
    );

    await waitFor(() =>
      expect(screen.queryByRole("list", { name: "Heard, not yet kept" })).toBeNull(),
    );
    expect(fake.calls).toEqual(["dismiss h-1"]);
  });

  it("Facts: a line corrected, a line forgotten with Undo, a line added, and what was dropped", async () => {
    const fake = memory();
    const { user, doc } = await openFiles(fake);
    expect(within(doc()).getByText("Rewritten 9:00 am · next 10:00 am")).toBeInTheDocument();
    expect(within(doc()).getByText("Ships to Asia.")).toBeInTheDocument();
    await user.click(
      within(doc()).getByRole("button", { name: `Correct this line: ${LANES.text}` }),
    );
    await user.type(
      within(doc()).getByRole("textbox", { name: "The right version" }),
      "Ships bulk cargo out of Rotterdam and Antwerp{Enter}",
    );
    await waitFor(() =>
      expect(statuses()).toContain(
        "Corrected. Atlas keeps your version through every rewrite; the old line is under Dropped.",
      ),
    );
    await user.click(within(doc()).getByRole("button", { name: `Remove: ${LANES.text}` }));
    await waitFor(() =>
      expect(statuses()).toContain(
        "Removed. Atlas leaves it out of every rewrite of your facts.Undo",
      ),
    );
    await user.type(
      within(doc()).getByRole("textbox", { name: "Add a fact" }),
      "We price in euros{Enter}",
    );
    await waitFor(() =>
      expect(fake.calls).toEqual([
        `fix business: ${LANES.text} → Ships bulk cargo out of Rotterdam and Antwerp`,
        `remove business: ${LANES.text}`,
        "add business: We price in euros",
      ]),
    );
  });

  it("Facts: Undo brings back a line Atlas moved to Archived memory to make room", async () => {
    const moved = {
      text: "Ships to Asia.",
      shown: "Ships to Asia.",
      why: "archived" as const,
      at: at(5),
      undo: "u-asia",
    };
    const business = {
      lines: [{ text: LANES.text, shown: LANES.text, source: LANES.source, at: at(1) }],
      rewrittenAt: null,
      nextAt: null,
      dropped: [moved],
    };
    const fake = memory(undefined, { ...FILES, business });
    const { user, doc } = await openFiles(fake);
    expect(
      within(doc()).getByText(/^Atlas moved it to Archived memory to make room/),
    ).toBeInTheDocument();

    await user.click(
      within(doc()).getByRole("button", { name: "Undo: Moved to Archived memory Ships to Asia." }),
    );

    await waitFor(() => expect(fake.calls).toEqual(["restore business: u-asia"]));
    await waitFor(() => expect(statuses()).toContain("Undone: Ships to Asia. Back in Facts."));
  });

  it("Preferences: read at the start of every session, and a way kept", async () => {
    const fake = memory();
    const { user, doc } = await openFiles(fake, "Preferences");
    expect(
      within(doc()).getByText("Atlas reads these at the start of every session"),
    ).toBeVisible();
    expect(within(doc()).getByText(FRIDAYS.text)).toBeInTheDocument();
    await user.type(
      within(doc()).getByRole("textbox", { name: "Tell Atlas how you like things done" }),
      "Always offer two times for a call{Enter}",
    );
    await waitFor(() =>
      expect(statuses()).toContain("Kept. Atlas reads it at the start of every session."),
    );
    expect(fake.calls).toEqual(["add preferences: Always offer two times for a call"]);
  });

  it("a line forgotten stays where it stood", async () => {
    const files = {
      ...FILES,
      about: {
        lines: [
          { text: "Covers the Nordics.", shown: "Covers the Nordics." },
          { text: "Flies on Fridays.", shown: "Flies on Fridays." },
        ],
        used: 300,
        cap: 1375,
      },
    };
    const { user, doc } = await openFiles(memory(undefined, files), "About you");
    await user.click(within(doc()).getByRole("button", { name: "Remove: Covers the Nordics." }));
    await waitFor(() =>
      expect(within(doc()).getAllByRole("listitem")[0]).toHaveTextContent(
        "Removed: Covers the Nordics.",
      ),
    );
  });

  it("Recently learned: Remove has Undo", async () => {
    const fake = memory();
    const { user } = await openFiles(fake);
    await user.click(screen.getByRole("button", { name: "See them" }));
    const learned = () => screen.getByRole("article", { name: "Recently learned" });
    await user.click(
      within(learned()).getByRole("button", {
        name: "Remove: Priya Shah decides Acme's renewals.",
      }),
    );
    expect(
      await within(learned()).findByRole("button", {
        name: "Undo: Removed Priya Shah decides Acme's renewals.",
      }),
    ).toBeInTheDocument();
    expect(fake.calls).toEqual(["remove about: Priya Shah decides Acme's renewals."]);
  });

  it("a correction to a line that changed meanwhile keeps its words for the next Correct", async () => {
    const fake = memory();
    const now = "Whitfield Freight ships from Rotterdam and Antwerp.";
    const changed = async () => {
      fake.files = {
        ...fake.files,
        business: {
          lines: [{ text: now, shown: now }],
          rewrittenAt: null,
          nextAt: null,
          dropped: [],
        },
      };
      throw new Error("changed");
    };
    const { user, doc } = await openFiles(fake, "Facts", { fixLine: changed });
    await user.click(
      within(doc()).getByRole("button", { name: `Correct this line: ${LANES.text}` }),
    );
    await user.type(
      within(doc()).getByRole("textbox", { name: "The right version" }),
      "Ships out of Antwerp{Enter}",
    );
    await waitFor(() =>
      expect(statuses()).toContain(
        "That line changed since you opened it. Here are your facts as they read now; your words are still in the box.",
      ),
    );
    expect(
      await within(doc()).findByText(/The line you were correcting changed since you opened it/),
    ).toHaveTextContent("your words go with you: “Ships out of Antwerp”.");
    await user.click(within(doc()).getByRole("button", { name: `Correct this line: ${now}` }));
    expect(within(doc()).getByRole("textbox", { name: "The right version" })).toHaveValue(
      "Ships out of Antwerp",
    );
  });

  it("a correction an older app kept in a shape it no longer reads is dropped, not shown", async () => {
    for (const kept of ["not json", JSON.stringify({ line: 3, text: null })]) {
      const fake = memory();
      const page = await openMainWindow({
        sources: fake.sources,
        bridge: {
          drafts: {
            read: () => ({
              drafts: { "memory:business-fix": { text: kept, files: [] } },
              error: null,
            }),
            setText: async () => null,
            setFiles: async () => null,
          },
        },
      });
      await searchTo(page.user, "What Atlas knows");
      await page.user.click(await screen.findByRole("button", { name: "Everything Atlas knows" }));
      await page.user.click(
        within(
          await screen.findByRole("navigation", { name: "What Atlas knows, by section" }),
        ).getByRole("button", { name: /^Facts/ }),
      );
      const doc = await screen.findByRole("article", { name: "Facts" });
      expect(
        within(doc).getByRole("button", { name: `Correct this line: ${LANES.text}` }),
      ).toBeInTheDocument();
      expect(within(doc).queryByRole("textbox", { name: "The right version" })).toBeNull();
      expect(within(doc).queryByText(/The line you were correcting changed/)).toBeNull();
      cleanup();
    }
  });

  it("How you sell: an answer edited and saved", async () => {
    const fake = memory();
    const { user, doc } = await openFiles(fake, "How you sell");
    expect(
      within(doc()).getAllByText("Empty. Atlas asks the first time it needs it.").length,
    ).toBeGreaterThan(0);
    await user.click(within(doc()).getByRole("button", { name: "Edit Who buys it" }));
    await user.type(within(doc()).getByRole("textbox", { name: "Edit Who buys it" }), "Importers");
    await user.click(within(doc()).getByRole("button", { name: "Save" }));
    expect(
      await within(doc()).findByText("Saved. Atlas reads How you sell before it writes for you."),
    ).toBeInTheDocument();
    expect(fake.calls).toEqual(["sell who_buys: Importers"]);
  });

  it("About you: a line edited, a line forgotten in its place with Undo, and something remembered", async () => {
    const fake = memory();
    const { user, doc } = await openFiles(fake, "About you");
    await user.click(within(doc()).getByRole("button", { name: "Remove: Covers the Nordics." }));
    expect(await within(doc()).findByText("Covers the Nordics.")).toBeInTheDocument();
    await user.click(
      within(doc()).getByRole("button", { name: "Undo: Removed Covers the Nordics." }),
    );
    await user.type(
      within(doc()).getByRole("textbox", { name: "Remember something" }),
      "Flies on Fridays{Enter}",
    );
    await waitFor(() =>
      expect(statuses()).toContain("Remembered. Atlas reads it at the start of every session."),
    );
    expect(fake.calls).toEqual([
      "remove about: Covers the Nordics.",
      "restore about: about:Covers the Nordics.",
      "add about: Flies on Fridays",
    ]);
  });

  it("Your voice: a line that isn't the rep, taken off with Undo", async () => {
    const fake = memory();
    const { user, doc } = await openFiles(fake, "Your voice");
    expect(within(doc()).getByText("Read from 412 emails you sent, Sep 19")).toBeInTheDocument();
    await user.click(
      within(doc()).getByRole("button", { name: "Not me: Writes warm, short emails." }),
    );
    await waitFor(() =>
      expect(statuses()).toContain("Taken off. Atlas won't write that way for you.Undo"),
    );
    expect(fake.calls).toEqual(["remove voice: Writes warm, short emails."]);
  });
});

describe("ways into Memory", () => {
  it("⌘K finds each memory file's section", async () => {
    const { user } = await openMainWindow({ sources: memory().sources });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "voice");
    await user.click(
      await within(screen.getByRole("listbox", { name: "Results" })).findByRole("option", {
        name: /Your voice.*Memory$/,
      }),
    );
    expect(await screen.findByRole("article", { name: "Your voice" })).toBeInTheDocument();
  });

  it("a Trail record of something learned opens its section", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "l",
          kind: "learned",
          text: "Priya Shah decides Acme's renewals",
          link: { to: "memory", tab: "learned" },
          hoursAgo: 3,
        },
      ],
      NOW,
    );
    const { user } = await openMainWindow({ sources: { ...memory().sources, ...trail.sources } });
    await searchTo(user, "What Atlas did");
    await unfoldTrail(user);
    await user.click(
      await screen.findByRole("button", { name: /Priya Shah decides Acme's renewals/ }),
    );
    expect(await screen.findByRole("article", { name: "Recently learned" })).toBeInTheDocument();
  });
});
