// Documents: what Atlas wrote for the user, a reader, unread marks, and Home's Today's output.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FakeDocuments, type FakeDocument } from "./fake-documents";
import { openMainWindow, settle } from "./open-main-window";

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
    { key: "watching", label: "Heads-up", lines: ["Northwind went quiet."] },
  ],
};

const DOCS: FakeDocument[] = [
  FRIDAY_BRIEF,
  { id: "brief-thu", kind: "morning", title: "Your Thursday brief", hoursAgo: 27, readAt: "x" },
  { id: "plan-q4", kind: "document", title: "Territory plan for Q4", hoursAgo: 20, readAt: "x" },
  { id: "check", kind: "routine", title: "Pipeline check", hoursAgo: 50 },
];

const breadcrumb = () => screen.getByRole("navigation", { name: "Breadcrumb" });
const homeWritten = () => screen.findByRole("region", { name: "Updates" });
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
  it("draws the unread brief as the first leaf, lists the rest of today's, and the brief opens in Documents, marked read", async () => {
    const fake = new FakeDocuments(
      [...DOCS, { id: "desk", kind: "routine", title: "Deal desk summary", hoursAgo: 1 }],
      NOW,
    );
    const { user } = await openMainWindow({ sources: fake.sources });
    const written = await homeWritten();
    const brief = within(written).getByRole("button", { name: /^Your Friday brief, / });
    expect(brief.closest('[data-behind="0"]')).not.toBeNull();
    expect(within(brief).getByText("Your Friday brief")).not.toHaveClass("font-normal");
    expect(brief).toHaveTextContent("Two renewals need you before noon.");
    expect(
      within(written).getByRole("button", { name: /^Deal desk summary/ }),
    ).toHaveAccessibleDescription(/Routine report/);
    expect(within(written).queryByRole("button", { name: /Your Thursday brief/ })).toBeNull();
    expect(within(written).queryByRole("button", { name: /Pipeline check/ })).toBeNull();

    await user.click(brief);
    expect(await reader("Your Friday brief")).toBeInTheDocument();
    expect(document.querySelector("main [data-page-column]")).toHaveAttribute(
      "data-page-column",
      "wide",
    );
    expect(within(breadcrumb()).getByRole("button", { name: "Home" })).toBeInTheDocument();
    expect(within(breadcrumb()).queryByRole("button", { name: "Documents" })).toBeNull();
    expect(
      screen.getByRole("heading", { level: 1, name: "Your Friday brief" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(fake.reads).toEqual(["brief-fri"]));

    await user.click(screen.getByRole("button", { name: "Back" }));
    const back = await homeWritten();
    expect(within(back).getByRole("button", { name: /^Deal desk summary/ })).toBeInTheDocument();
    // Read, its title steps back.
    const read = within(back).getByRole("button", { name: "Your Friday brief" });
    expect(within(read).getByText("Your Friday brief")).toHaveClass("font-normal");
  });

  it("with nothing written today, Home draws no Today's output", async () => {
    const fake = new FakeDocuments(
      DOCS.filter((doc) => doc !== FRIDAY_BRIEF),
      NOW,
    );
    await openMainWindow({ sources: fake.sources });
    await screen.findByRole("group", { name: "Quick prompts" });
    await settle();

    expect(screen.queryByRole("region", { name: "Updates" })).not.toBeInTheDocument();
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

    const glance = screen.getByRole("list", { name: "At a glance" });
    expect(glance).toHaveTextContent("4 documents");
    expect(glance).toHaveTextContent("2 unread");
    expect(screen.queryByText("Atlas wrote 1 document for you today.")).toBeNull();
    const today = screen.getByRole("region", { name: "Today" });
    const friday = within(today).getByRole("button", { name: /Your Friday brief/ });
    expect(friday).toHaveAccessibleName("Your Friday brief, unread");
    expect(friday).toHaveAccessibleDescription(/^Morning brief/);
    const tabs = screen.getByRole("tablist", { name: "Kinds of document" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["All 4", "Morning briefs 2", "Routine reports 1", "From your chats 1"]);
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
    expect(within(breadcrumb()).getByRole("button", { name: "Library" })).toBeInTheDocument();
    expect(within(breadcrumb()).queryByRole("button", { name: "Home" })).toBeNull();
    expect(
      within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
        name: "Library",
      }),
    ).toHaveAttribute("aria-current", "page");

    await user.click(within(tabs).getByRole("tab", { name: "From your chats 1" }));
    const chats = screen.getByRole("region", { name: "From your chats" });
    expect(within(chats).getAllByRole("button")[0]).toHaveTextContent(
      "Territory plan for Q4Yesterday",
    );
    expect(chats).toHaveTextContent("The last thirty days. Each file also stays in its chat.");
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
    await screen.findByRole("region", { name: "Updates" });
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
    await waitFor(() =>
      expect(screen.queryByText("Atlas couldn't read some of your documents just now.")).toBeNull(),
    );
    expect(screen.getByRole("list", { name: "At a glance" })).toHaveTextContent("4 documents");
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
    ).toEqual(["Top priority", "First move", "Heads-up"]);
    expect(brief).toHaveTextContent("Call Acme before their board meets.");
    // What it was written from stands beside it, each opening where it is kept.
    const beside = within(brief).getByRole("complementary", { name: "With it" });
    const sources = within(beside).getByRole("region", { name: "What Atlas read" });
    expect(sources).toHaveTextContent("Re: Acme renewalPriya Shah, Tuesday");
    expect(sources).toHaveTextContent("Globex terms v3connect your mailbox to open this");
    expect(within(sources).queryByRole("button", { name: /Globex terms/ })).toBeNull();
    const opened = vi.spyOn(window.atlas.links, "open");
    await user.click(within(sources).getByRole("button", { name: /^Re: Acme renewal/ }));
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

describe("Documents is rows", () => {});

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

  it("filters documents inline and copies an open document from the reader header", async () => {
    const { user } = await openDocuments(new FakeDocuments(DOCS, NOW));
    const writeText = vi
      .spyOn(window.navigator.clipboard, "writeText")
      .mockResolvedValue(undefined);

    const filter = screen.getByRole("searchbox", { name: "Filter documents" });
    await user.type(filter, "territory");
    expect(screen.getByRole("button", { name: "Territory plan for Q4" })).toBeVisible();
    expect(screen.queryByRole("button", { name: /Your Friday brief/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Clear filter" }));
    expect(screen.getByRole("button", { name: "Your Friday brief, unread" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Your Friday brief, unread" }));
    const open = await reader("Your Friday brief");
    await user.click(within(open).getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(
      expect.stringContaining("Call Acme before their board meets."),
    );
    expect(within(open).getByRole("button", { name: "Copied" })).toBeVisible();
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
