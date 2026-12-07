// Documents: what Atlas wrote for the user, a reader, unread marks, and Home's Today's output.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OFFLINE_AFTER_MS } from "../../src/shared/reach";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { main, openMainWindow, searchTo, settle, signIn } from "./open-main-window";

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
    expect(brief).toHaveClass("unread-rest");
    expect(brief).toHaveTextContent("Two renewals need you before noon.");
    expect(
      within(written).getByRole("button", { name: /^Deal desk summary/ }),
    ).toHaveAccessibleDescription(/Routine report/);
    expect(within(written).queryByRole("button", { name: /Your Thursday brief/ })).toBeNull();
    expect(within(written).queryByRole("button", { name: /Pipeline check/ })).toBeNull();

    await user.click(brief);
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    expect(within(breadcrumb()).getByRole("button", { name: "Home" })).toBeInTheDocument();
    expect(within(breadcrumb()).queryByRole("button", { name: "Documents" })).toBeNull();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your Friday brief" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(fake.reads).toEqual(["brief-fri"]));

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

    expect(screen.getByText("Atlas wrote 1 document for you today.")).toBeInTheDocument();
    const today = screen.getByRole("region", { name: "Today" });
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
    expect(within(yesterday).getAllByRole("button")[0]).toHaveAccessibleName(
      "Territory plan for Q4",
    );
    expect(within(yesterday).getAllByRole("button")[0]).toHaveAccessibleDescription(
      /^From your chats/,
    );
    const [firstRow] = within(yesterday).getAllByRole("button");
    expect(firstRow).toHaveTextContent(/1:30 pm$/);
    const unread = within(today)
      .getByRole("button", { name: "Your Friday brief, unread" })
      .querySelector(".font-medium");
    expect(unread).toHaveTextContent("Your Friday brief");
    expect(unread).not.toHaveClass("font-bold");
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
    expect(brief).toHaveTextContent(
      /^Friday, October 9Two renewals need you before noon\.8:30 am$/,
    );
    expect(report).toHaveTextContent(`Pipeline check${said}7:30 am`);
    expect(brief).toHaveAccessibleName("Friday, October 9, unread");
    expect(brief).toHaveAccessibleDescription(/^Morning brief/);
    expect(today).not.toHaveTextContent(/Sources/);
    const page = within(screen.getByRole("region", { name: "Yesterday" })).getByRole("button");
    expect(page).toHaveTextContent(/^IPL dashboardDashboard creation\d{1,2}:\d{2} [ap]m$/);
    expect(page).toHaveAccessibleName("IPL dashboard, unread");
    expect(page).toHaveAccessibleDescription(/^From your chats/);
    expect(page.querySelector("[data-icon]")).toHaveAttribute("data-icon", "dashboard");
  });

  it("before Atlas has written anything, it says so rather than that the rep read it all", async () => {
    const { user } = await openMainWindow({ sources: new FakeDocuments([], NOW).sources });
    await user.keyboard("{Meta>}k{/Meta}");
    await user.type(screen.getByRole("combobox", { name: "Search" }), "Documents");
    await user.keyboard("{Enter}");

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

  it.each([false, true])(
    "Escape closes Share before leaving the document reader (offline: %s)",
    async (offline) => {
      const fake = new FakeDocuments(
        [...DOCS, { id: "notes", kind: "document", title: "Launch notes", file: "f-notes" }],
        NOW,
      );
      const { user, engine } = await openMainWindow({
        sources: {
          ...fake.sources,
          file: async () => ({
            id: "f-notes",
            name: "notes.md",
            kind: "markdown",
            at: NOW.toISOString(),
            retained: true,
          }),
          shares: async () => ({ shares: [], reachable: false }),
        },
      });
      await searchTo(user, "Documents");
      await user.click(await screen.findByRole("tab", { name: "From your chats 2" }));
      await user.click(screen.getByRole("button", { name: /Launch notes/ }));
      const documentReader = await reader("Launch notes");
      const share = await within(documentReader).findByRole("button", { name: "Share" });
      await user.click(share);
      const panel = within(documentReader).getByRole("region", { name: "Sharing notes.md" });
      const download = await within(panel).findByRole("button", { name: "Download" });
      await user.tab();
      expect(download).toHaveFocus();

      if (offline) {
        signIn.verdict = "unreachable";
        engine.refusing = true;
        await act(async () => engine.drop());
        act(() => {
          vi.setSystemTime(NOW.getTime() + OFFLINE_AFTER_MS);
          main.atlasReach.hear("unreachable");
        });
        expect(share).toBeDisabled();
        expect(panel).toBeInTheDocument();
        expect(download).toHaveFocus();
      }

      await user.keyboard("{Escape}");

      expect(documentReader).toBeInTheDocument();
      expect(panel).not.toBeInTheDocument();
      expect(offline ? screen.getByRole("main") : share).toHaveFocus();

      await user.keyboard("{Escape}");

      expect(await screen.findByRole("tab", { selected: true })).toHaveTextContent("Everything");
      expect(documentReader).not.toBeInTheDocument();
    },
  );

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

describe("a read that fails behind a list the page already had", () => {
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

describe("Documents is rows", () => {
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

describe("an open document is a reading page", () => {
  it("rests focus on what scrolls it; the arrows scroll it, from rest too, and never enter the ask box", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    await user.click(screen.getByRole("button", { name: "Your Friday brief, unread" }));
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    const main = screen.getByRole("main");
    await waitFor(() => expect(document.activeElement).toBe(main));
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    main.scrollTop = 0;
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(main);
    expect(main.scrollTop).toBe(40);
    act(() => (document.activeElement as HTMLElement | null)?.blur());
    await user.keyboard("{ArrowUp}");
    expect(document.activeElement).toBe(main);
    expect(main.scrollTop).toBe(0);
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(document.activeElement).toBe(main);
  });
});
