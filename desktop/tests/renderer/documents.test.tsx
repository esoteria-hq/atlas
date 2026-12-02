// Documents (old Atlas views/atlas/DocumentsScreen.tsx, DocumentsReader.tsx, HomeDocs.tsx): what
// Atlas wrote for the rep, today's on top and each kind under its tab, a reader with its sections
// and the others of its kind, unread marks that clear on opening, and Home's Today's output: the
// morning brief open as a card while unread, every other document made today a row each, read or
// not (Akash 2026-10-30; the developer, 2026-11-04).
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { openMainWindow, settle } from "./open-main-window";

/** Friday Oct 9 2026, 9:30 am. */
const NOW = new Date(2026, 9, 9, 9, 30);

const FRIDAY_BRIEF: FakeDocument = {
  id: "brief-fri",
  kind: "morning",
  title: "Your Friday brief",
  line: "Two renewals need you before noon.",
  points: ["Acme's board meets at 2 pm.", "Globex wants the new terms."],
  hoursAgo: 3,
  sources: {
    records: [
      {
        title: "Re: Acme renewal",
        detail: "Priya Shah, Tuesday",
        open: { url: "https://mail.example/acme" },
      },
      { title: "Pipeline check", open: { link: { to: "document", id: "brief-thu" } } },
      { title: "Globex terms v3", unavailable: "connect your mailbox to open this" },
    ],
    more: 0,
  },
  sections: [
    { key: "lead", label: "Top priority", lines: ["Call Acme before their board meets."] },
    { key: "first_move", label: "First move", lines: ["Send Globex the renewal terms."] },
  ],
};

const DOCS: FakeDocument[] = [
  FRIDAY_BRIEF,
  { id: "brief-thu", kind: "morning", title: "Your Thursday brief", hoursAgo: 27, readAt: "x" },
  // A document from a chat is read from when it was made.
  { id: "plan-q4", kind: "document", title: "Territory plan for Q4", hoursAgo: 20, readAt: "x" },
  { id: "check", kind: "routine", title: "Pipeline check", hoursAgo: 50 },
];

const breadcrumb = () => screen.getByRole("navigation", { name: "Breadcrumb" });
const homeWritten = () => screen.findByRole("region", { name: "Today" });
const reader = (title: string) => screen.findByRole("article", { name: title });

async function openDocuments(fake: FakeDocuments) {
  const page = await openMainWindow({ sources: fake.sources });
  await page.user.keyboard("{Meta>}k{/Meta}");
  await page.user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
  await page.user.keyboard("{Enter}");
  await screen.findByRole("tablist", { name: "Kinds of document" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("Home's Today's output", () => {
  it("draws the unread brief as a raised row, lists the rest of today's, and the brief opens in Documents, marked read", async () => {
    const fake = new FakeDocuments(
      [...DOCS, { id: "desk", kind: "routine", title: "Deal desk summary", hoursAgo: 1 }],
      NOW,
    );
    const { user } = await openMainWindow({ sources: fake.sources });
    const written = await homeWritten();
    const brief = within(written).getByRole("button", { name: /^Your Friday brief, / });
    // Unread at rest: the resting card, not the keyboard's raise (R134).
    expect(brief).toHaveClass("unread-rest");
    expect(brief).toHaveTextContent("Two renewals need you before noon.");
    // R136: its printed heading, then its state; what it is goes in its description.
    expect(
      within(written).getByRole("button", { name: /^Deal desk summary/ }),
    ).toHaveAccessibleDescription(/Routine report/);
    // What Atlas wrote before today is on Documents, read or not.
    expect(within(written).queryByRole("button", { name: /Your Thursday brief/ })).toBeNull();
    expect(within(written).queryByRole("button", { name: /Pipeline check/ })).toBeNull();

    await user.click(brief);
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    // Opened from Home, it goes back to Home (Rule B.4: a document to where it was opened from).
    expect(within(breadcrumb()).getByRole("button", { name: "Home" })).toBeInTheDocument();
    expect(within(breadcrumb()).queryByRole("button", { name: "Documents" })).toBeNull();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your Friday brief" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(fake.reads).toEqual(["brief-fri"]));

    // Read, the brief is a row like the rest of today's.
    await user.click(screen.getByRole("button", { name: "Back" }));
    const back = await homeWritten();
    expect(within(back).getByRole("button", { name: /^Deal desk summary/ })).toBeInTheDocument();
    expect(within(back).getByRole("button", { name: "Your Friday brief" })).toBeInTheDocument();
    expect(within(back).getByRole("button", { name: "Your Friday brief" })).not.toHaveClass(
      "unread-rest",
    );
  });

  it("stands above what needs the user, the brief its first row, with no Later key on Home", async () => {
    const fake = new FakeDocuments(DOCS, NOW);
    await openMainWindow({ sources: fake.sources });
    const written = await homeWritten();
    const needs = screen.queryByRole("region", { name: "Needs you" });
    if (needs)
      expect(
        written.compareDocumentPosition(needs) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    expect(within(written).queryByRole("button", { name: "Later" })).toBeNull();
    expect(
      within(written).getByRole("button", { name: /^Your Friday brief, / }),
    ).toBeInTheDocument();
  });

  it("with nothing written today, Home draws no Today's output", async () => {
    const fake = new FakeDocuments(
      DOCS.filter((doc) => doc !== FRIDAY_BRIEF),
      NOW,
    );
    await openMainWindow({ sources: fake.sources });
    await screen.findByRole("textbox", { name: "Ask Atlas" });
    await settle();

    expect(screen.queryByRole("region", { name: "Today" })).not.toBeInTheDocument();
  });

  it("an Atlas that writes no documents yet shows no stack on Home and no Documents in ⌘K", async () => {
    const { user } = await openMainWindow({
      sources: { backs: { proactivity: false, briefs: false } },
      served: { documents: "empty" },
    });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("region", { name: "Documents" })).toBeNull();

    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
    const results = within(screen.getByRole("listbox", { name: "Results" }));
    expect(results.getByRole("option", { name: /Ask Atlas/ })).toBeInTheDocument();
    expect(results.queryByRole("option", { name: /^Documents/ })).toBeNull();
  });
});

describe("the Documents page", () => {
  it("puts today's on top and each kind under its tab, the unread marked", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));

    expect(
      // R51: the raise says which are unread; the line says only what landed today.
      screen.getByText("Atlas wrote 1 document for you today."),
    ).toBeInTheDocument();
    const today = screen.getByRole("region", { name: "Today" });
    // R101, R136: today's are rows, as every other list's; an unread row is named by its printed
    // title, then `, unread`; its kind is in its description.
    const friday = within(today).getByRole("button", { name: /Your Friday brief/ });
    expect(friday).toHaveAccessibleName("Your Friday brief, unread");
    expect(friday).toHaveAccessibleDescription(/^Morning brief/);
    const tabs = screen.getByRole("tablist", { name: "Kinds of document" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["Everything 4", "Morning briefs 2", "Routine reports 1", "From your chats 1"]);
    const yesterday = screen.getByRole("region", { name: "Yesterday" });
    expect(
      within(yesterday)
        .getAllByRole("button")
        .map((row) => row.textContent),
    ).toEqual(["Territory plan for Q41:30 pm", "Your Thursday brief6:30 am"]);
    // The kind word is in the row's description, never drawn (R51); a read row's name is its
    // printed title alone (R136).
    expect(within(yesterday).getAllByRole("button")[0]).toHaveAccessibleName(
      "Territory plan for Q4",
    );
    expect(within(yesterday).getAllByRole("button")[0]).toHaveAccessibleDescription(
      /^From your chats/,
    );
    // The title leads each row and the time ends it; an unread title is weight 500, not bold.
    const [firstRow] = within(yesterday).getAllByRole("button");
    expect(firstRow).toHaveTextContent(/1:30 pm$/);
    const unread = within(today)
      .getByRole("button", { name: "Your Friday brief, unread" })
      .querySelector(".font-medium");
    expect(unread).toHaveTextContent("Your Friday brief");
    expect(unread).not.toHaveClass("font-bold");
    // The way back: the top bar names Home above Documents.
    expect(within(breadcrumb()).getByRole("button", { name: "Home" })).toBeInTheDocument();

    await user.click(within(tabs).getByRole("tab", { name: "From your chats 1" }));
    const chats = screen.getByRole("region", { name: "From your chats" });
    expect(within(chats).getAllByRole("button")[0]).toHaveTextContent(
      "Territory plan for Q4Yesterday",
    );
    expect(chats).toHaveTextContent("The last thirty days. Each file also stays in its chat.");
  });

  it("gives every card one shape: kind, where it came from and time; a real heading; one line; no Sources", async () => {
    const said = "Three deals slipped a stage this week; Globex is the largest.";
    const fake = new FakeDocuments(
      [
        // A brief that names nothing but its kind is headed by its day.
        { ...FRIDAY_BRIEF, id: "brief", title: "Morning brief", hoursAgo: 1 },
        {
          id: "report",
          kind: "routine",
          title: "Pipeline check",
          from: "Pipeline check",
          line: said,
          file: "file-report",
          hoursAgo: 2,
        },
        {
          id: "page",
          kind: "document",
          title: "IPL dashboard",
          from: "Dashboard creation",
          page: true,
          file: "file-page",
          hoursAgo: 20,
        },
      ],
      NOW,
    );
    await openDocuments(fake);

    const today = screen.getByRole("region", { name: "Today" });
    const [brief, report] = within(today).getAllByRole("button");
    // R101: two-line rows; the kind is said by the mark and the row's name, the time shows on
    // the row you are on, and the second line is the document's own first line.
    expect(brief).toHaveTextContent(
      /^Friday, October 9Two renewals need you before noon\.8:30 am$/,
    );
    expect(report).toHaveTextContent(`Pipeline check${said}7:30 am`);
    expect(brief).toHaveAccessibleName("Friday, October 9, unread");
    expect(brief).toHaveAccessibleDescription(/^Morning brief/);
    // Sources stay in the reader, folded at the bottom.
    expect(today).not.toHaveTextContent(/Sources/);
    const page = within(screen.getByRole("region", { name: "Yesterday" })).getByRole("button");
    // R51: two lines, never three: the heading over where it came from; the kind word is not
    // drawn, and is in the row's name.
    expect(page).toHaveTextContent(/^IPL dashboardDashboard creation\d{1,2}:\d{2} [ap]m$/);
    expect(page).toHaveAccessibleName("IPL dashboard, unread");
    expect(page).toHaveAccessibleDescription(/^From your chats/);
    // A web page has its own icon.
    expect(page.querySelector("[data-icon]")).toHaveAttribute("data-icon", "dashboard");
  });

  it("before Atlas has written anything, it says so rather than that the rep read it all", async () => {
    const { user } = await openMainWindow({ sources: new FakeDocuments([], NOW).sources });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
    await user.keyboard("{Enter}");

    // One line (R29).
    expect(
      await screen.findByRole("heading", { name: "Atlas hasn't written anything for you yet." }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/you've read/)).toBeNull();
  });

  it("Back to the list keeps the tab the rep picked", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    await user.click(screen.getByRole("tab", { name: "From your chats 1" }));
    await user.click(screen.getByRole("button", { name: /Territory plan for Q4/ }));
    await reader("Territory plan for Q4");

    await user.click(screen.getByRole("button", { name: "Back" }));

    expect(await screen.findByRole("tab", { selected: true })).toHaveTextContent("From your chats");
  });

  it("when Atlas can't read them it says so, and Try again reads again", async () => {
    const fake = new FakeDocuments(DOCS, NOW);
    fake.failing = true;
    const { user } = await openMainWindow({ sources: fake.sources });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
    await user.keyboard("{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Atlas couldn't read your documents. Nothing was changed.",
    );
    fake.failing = false;
    await user.click(screen.getAllByRole("button", { name: "Try again" })[0] as HTMLElement);

    expect(await screen.findByRole("region", { name: "Today" })).toBeInTheDocument();
  });
});

describe("a read that fails behind a list the page already had (R110)", () => {
  it("keeps the list, with no bare error over it", async () => {
    const fake = new FakeDocuments(DOCS, NOW);
    let failures = 0;
    const sources = {
      ...fake.sources,
      documents: async () => {
        if (fake.failing) failures += 1;
        return fake.sources.documents();
      },
    };
    const { user } = await openMainWindow({ sources });
    const toDocuments = async () => {
      await user.keyboard("{Meta>}k{/Meta}");
      await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
      await user.keyboard("{Enter}");
      await screen.findByRole("heading", { level: 1, name: "Documents" });
    };
    await toDocuments();
    expect(await screen.findAllByText(FRIDAY_BRIEF.title)).not.toHaveLength(0);

    // Atlas stops answering; the user goes Home and comes back once the list is old enough to be
    // read again, and that read fails.
    fake.failing = true;
    await user.click(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Home",
      }),
    );
    await screen.findByRole("region", { name: "Today" });
    vi.setSystemTime(NOW.getTime() + 60_000);
    const before = failures;
    await toDocuments();
    await waitFor(() => expect(failures).toBeGreaterThan(before));
    await settle();

    expect(screen.queryByText(/couldn't read your documents/)).toBeNull();
    expect(screen.getAllByText(FRIDAY_BRIEF.title)).not.toHaveLength(0);
  });
});

describe("documents Atlas couldn't all read", () => {
  it("the page says some are missing, and Try again reads again", async () => {
    const fake = new FakeDocuments(
      DOCS.map((doc) => ({ ...doc, readAt: "x" })),
      NOW,
    );
    fake.unreadable = true;
    const { user } = await openDocuments(fake);

    expect(
      await screen.findByText("Atlas couldn't read some of your documents just now."),
    ).toBeInTheDocument();
    fake.unreadable = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Atlas wrote 1 document for you today.")).toBeInTheDocument();
  });
});

describe("the reader", () => {
  it("shows the sections with an index, and Earlier steps through the others of its kind in place", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    await user.click(
      within(screen.getByRole("region", { name: "Today" })).getByRole("button", {
        name: /Your Friday brief/,
      }),
    );

    const brief = await reader("Your Friday brief");
    const index = within(brief).getByRole("navigation", { name: "Sections" });
    expect(
      within(index)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Top priority", "First move"]);
    expect(brief).toHaveTextContent("Call Acme before their board meets.");
    // What Atlas read comes last, folded under its arrow until the user opens it (2026-10-22).
    const sources = within(brief).getByRole("region", { name: "Recorded sources" });
    const words = within(brief).getByText("Call Acme before their board meets.");
    expect(words.compareDocumentPosition(sources) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const arrow = within(sources).getByRole("button", { name: /What Atlas read/ });
    expect(arrow).toHaveAttribute("aria-expanded", "false");
    expect(within(sources).queryByRole("button", { name: "Open it" })).toBeNull();
    await user.click(arrow);
    expect(arrow).toHaveAttribute("aria-expanded", "true");
    expect(sources).toHaveTextContent("Re: Acme renewal, Priya Shah, Tuesday · Open it");
    expect(sources).toHaveTextContent("Globex terms v3 · connect your mailbox to open this");
    const opened = vi.spyOn(window.atlas.links, "open");
    await user.click(within(sources).getAllByRole("button", { name: "Open it" })[0] as HTMLElement);
    expect(opened).toHaveBeenCalledWith("https://mail.example/acme");
    expect(within(brief).getByRole("button", { name: "Later" })).toBeDisabled();

    await user.click(within(brief).getByRole("button", { name: "Earlier: Thu Oct 8" }));
    expect(await reader("Your Thursday brief")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("tablist", { name: "Kinds of document" })).toBeInTheDocument();
  });

  it("a document no longer kept says so, with the way to all of them", async () => {
    const fake = new FakeDocuments(DOCS, NOW);
    const { user } = await openMainWindow({
      sources: { ...fake.sources, document: async () => null },
    });
    await user.click(
      within(await homeWritten()).getByRole("button", { name: /^Your Friday brief, / }),
    );

    expect(
      await screen.findByRole("heading", { name: "This document isn't here any more." }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "All documents" }));
    expect(await screen.findByRole("tablist", { name: "Kinds of document" })).toBeInTheDocument();
  });
});

describe("Documents is rows (R101)", () => {
  it("the tabs sit above everything, and no row is raised at rest: unread is weight", async () => {
    await openDocuments(new FakeDocuments(DOCS, NOW));
    const tabs = screen.getByRole("tablist", { name: "Kinds of document" });
    const today = screen.getByRole("region", { name: "Today" });
    expect(tabs.compareDocumentPosition(today) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    for (const row of document.querySelectorAll("main li button[data-roving]"))
      expect(row).not.toHaveClass("raise");
    const unread = within(today)
      .getByRole("button", { name: /, unread$/ })
      .querySelector(".font-medium.text-ink");
    expect(unread).not.toBeNull();
    // No tile grid is left.
    expect(document.querySelector("main .grid-cols-2")).toBeNull();
  });
});

describe("where a document goes back to (Rule B.4, Rule C.6)", () => {
  it("opened from Home, its crumb is Home and Escape lands on the Home row that opened it", async () => {
    const fake = new FakeDocuments(DOCS, NOW);
    const { user } = await openMainWindow({ sources: fake.sources });
    const written = await homeWritten();
    const brief = within(written).getByRole("button", { name: "Your Friday brief, unread" });
    act(() => brief.focus());
    await user.keyboard("{Enter}");
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    expect(within(breadcrumb()).getByRole("button", { name: "Home" })).toBeInTheDocument();
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    await user.keyboard("{Escape}");
    const back = await homeWritten();
    await waitFor(() =>
      expect(document.activeElement).toBe(
        within(back).getByRole("button", { name: "Your Friday brief" }),
      ),
    );
  });

  it("opened from Documents, its crumb is Documents", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    await user.click(screen.getByRole("button", { name: "Your Friday brief, unread" }));
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    expect(within(breadcrumb()).getByRole("button", { name: "Documents" })).toBeInTheDocument();
    expect(within(breadcrumb()).queryByRole("button", { name: "Home" })).toBeNull();
  });
});

describe("an open document is a reading page (R135)", () => {
  it("rests focus on what scrolls it; the arrows scroll it, from rest too, and never enter the ask box", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    await user.click(screen.getByRole("button", { name: "Your Friday brief, unread" }));
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    const main = screen.getByRole("main");
    await waitFor(() => expect(document.activeElement).toBe(main));
    // From rest (a field gave focus up on Escape): the arrow puts focus on main and scrolls it.
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    main.scrollTop = 0;
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(main);
    expect(main.scrollTop).toBe(40);
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    await user.keyboard("{ArrowUp}");
    expect(document.activeElement).toBe(main);
    expect(main.scrollTop).toBe(0);
    // No arrow enters a field or a key: the ask box is reached by Tab only.
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(document.activeElement).toBe(main);
  });
});
