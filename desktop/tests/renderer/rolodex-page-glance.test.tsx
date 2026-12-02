// A Rolodex page read short first (docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md):
// "At a glance" says who they are, where things stand marked whose move it is, and the next step;
// the whole page sits under it as folded rows, each with its preview, opening to that section's own
// words exactly as the page has them (the user, 2026-11-07: "the actual section, never a summary").
// Show the full page opens every row and Fold it all closes them; Touches show the newest three;
// Who owes what the soonest three; a page with no overview yet shows every row open.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";

const TOUCHES = [
  "- 2026-10-22 · email · She asked for pricing by Friday.",
  "- 2026-10-18 · meeting · Security review with Raj.",
  "- 2026-10-08 · email · She shared the pilot's goals.",
  "- 2026-10-03 · meeting · The Northwind kickoff.",
  "- 2026-09-29 · email · First reply to your intro.",
].join("\n");

// Sized as the user asked: four to five lines, never the whole story.
const OVERVIEW = {
  who:
    "Priya Shah is VP Sales at Northwind and runs the pilot you are selling them; you met her at" +
    " the Northwind kickoff on 3 Oct, and she signs off on the expansion.",
  standing: [
    {
      move: "user" as const,
      text: "Send her the pricing she asked for on 21 Oct; it is due Friday 25 Oct.",
    },
    {
      move: "them" as const,
      text: "She is taking the security review to Raj Mehta, who has not answered since 18 Oct.",
    },
    {
      move: "none" as const,
      text: "The pilot deal is negotiating at $30,000, closing in November.",
    },
  ],
  next: "Send the pricing before Friday's call, and ask whether Raj has the security review.",
  written: "2026-10-23",
};

const SECTIONS = [
  {
    heading: "About them",
    preview: "VP Sales running the pilot; met at the kickoff",
    markdown: "Priya runs the Northwind pilot and reports to their CEO.",
  },
  {
    heading: "Deals",
    preview: "The pilot, negotiating at $30,000",
    markdown: "- The pilot: negotiating, $30,000, closing in November.",
  },
  {
    heading: "Touches from mail and calendar",
    preview: "Five touches since 29 Sep",
    markdown: TOUCHES,
  },
];

function priya(fields: Partial<Parameters<typeof pageOf>[1]> = {}) {
  return pageOf(
    entryOf({
      path: "people/priya-shah.md",
      name: "Priya Shah",
      tab: "clients",
      emails: ["priya@northwind.com"],
    }),
    {
      handles: ["priya@northwind.com"],
      owes: [
        { who: "user", what: "send pricing", due: "2026-10-25", lapsed: false },
        { who: "them", what: "the security review", due: "2026-10-28", lapsed: false },
        { who: "user", what: "the order form", due: "2026-11-02", lapsed: false },
        { who: "user", what: "a reference call", due: "2026-10-24", lapsed: false },
      ],
      body: "Priya runs the Northwind pilot.",
      overview: OVERVIEW,
      sections: SECTIONS,
      ...fields,
    },
  );
}

async function open(page: ReturnType<typeof priya>) {
  const engine = new FakeEngine();
  engine.rolodexPages.add(page);
  return openIn(engine);
}

async function openIn(engine: FakeEngine) {
  const window = await openMainWindow({ engine });
  await railTo(window.user, "Rolodex");
  await window.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
  return window;
}

const fold = (name: string) => screen.getByRole("button", { name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});

afterEach(() => vi.useRealTimers());

it("leads with At a glance: who they are, where things stand by whose move, and what's next", async () => {
  await open(priya());

  const glance = await screen.findByRole("region", { name: "At a glance" });
  expect(glance).toHaveTextContent(OVERVIEW.who);
  expect(glance).toHaveTextContent(`Your move${OVERVIEW.standing[0]?.text}`);
  expect(glance).toHaveTextContent(`Waiting on them${OVERVIEW.standing[1]?.text}`);
  expect(glance).toHaveTextContent(`Standing${OVERVIEW.standing[2]?.text}`);
  expect(glance).toHaveTextContent(`Next: ${OVERVIEW.next}`);
});

it("folds the page into rows with previews, each opening to its section word for word", async () => {
  const { user } = await open(priya());

  const page = await screen.findByRole("region", { name: "The page" });
  // R111: the sections fill the page's width under a drawn label, its fold-all key on that line.
  expect(within(page).getByRole("heading", { level: 2, name: "The page" })).toBeVisible();
  expect(
    within(page).getByRole("heading", { level: 2, name: "The page" }).parentElement,
  ).toContainElement(within(page).getByRole("button", { name: "Show the full page" }));
  expect(fold("Deals")).toHaveAttribute("aria-expanded", "false");
  expect(page).toHaveTextContent("The pilot, negotiating at $30,000");
  expect(screen.queryByText("The pilot: negotiating, $30,000, closing in November.")).toBeNull();

  await user.click(fold("Deals"));

  expect(fold("Deals")).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText("The pilot: negotiating, $30,000, closing in November.")).toBeVisible();
});

it("Show the full page opens every row and Fold it all closes them", async () => {
  const { user } = await open(priya());

  await user.click(await screen.findByRole("button", { name: "Show the full page" }));
  for (const section of SECTIONS)
    expect(fold(section.heading)).toHaveAttribute("aria-expanded", "true");

  await user.click(screen.getByRole("button", { name: "Fold it all" }));
  for (const section of SECTIONS)
    expect(fold(section.heading)).toHaveAttribute("aria-expanded", "false");
});

it("draws no fold-all key for fewer than three sections, and no line when there is nothing to say (R52)", async () => {
  await open(priya({ sections: SECTIONS.slice(0, 2), owes: [] }));
  await screen.findByRole("region", { name: "The page" });
  expect(screen.queryByRole("button", { name: "Show the full page" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Fold it all" })).toBeNull();
  // Never in touch, nothing owed: the page says nothing, and the box is the one invitation.
  expect(screen.queryByText("Atlas keeps this page from every touch.")).toBeNull();
  expect(screen.queryByRole("button", { name: /^Fix Priya's page/ })).toBeNull();
  expect(document.querySelectorAll("[data-ask-cue]")).toHaveLength(0);
});

it("shows the newest three touches, and all of them on Show all touches", async () => {
  const { user } = await open(priya());

  await user.click(await screen.findByRole("button", { name: "Touches from mail and calendar" }));
  expect(screen.queryByText(/The Northwind kickoff\./)).toBeNull();
  expect(screen.getByText(/She shared the pilot's goals\./)).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Show all touches (2 more)" }));
  expect(screen.getByText(/First reply to your intro\./)).toBeVisible();
});

it("a touch's account, the user's own mailbox, is words, never a link to write to it", async () => {
  const { user } = await open(
    priya({
      sections: [
        {
          heading: "Touches",
          preview: null,
          markdown:
            "- 2026-10-22 · email · “Pricing” · 2 messages, last from Priya Shah · dana@verification.example",
        },
      ],
    }),
  );

  await user.click(await screen.findByRole("button", { name: "Touches" }));
  expect(screen.getByText(/last from Priya Shah · dana@verification\.example/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "dana@verification.example" })).toBeNull();
});

it("folds the page's facts into one bar, its line a summary of them, opened by its key", async () => {
  const { user } = await open(
    priya({
      entry: entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        tab: "clients",
        emails: ["priya@northwind.com"],
        waiting_on_user: true,
      }),
      links_to: [
        { path: "people/raj-mehta.md", name: "Raj Mehta" },
        { path: "people/dana-kim.md", name: "Dana Kim" },
      ],
    }),
  );

  const bar = await screen.findByRole("button", { name: /^On this page/ });
  expect(bar).toHaveAttribute("aria-expanded", "false");
  expect(bar).toHaveTextContent(
    "priya@northwind.com · They wrote last and wait on you · You owe 3 · They owe 1 · Tied to 2 people",
  );
  expect(bar).toHaveTextContent(/Show$/);
  // Folded, the facts themselves are not on the page.
  expect(screen.queryByRole("region", { name: "Who owes what" })).toBeNull();
  expect(screen.queryByText("Page updated")).toBeNull();

  await user.click(bar);

  expect(bar).toHaveAttribute("aria-expanded", "true");
  expect(bar).toHaveTextContent(/Hide$/);
  const facts = screen.getByRole("region", { name: "On this page" });
  expect(within(facts).getByRole("region", { name: "Contact" })).toHaveTextContent(
    "Reached atpriya@northwind.com",
  );
  expect(within(facts).getByRole("region", { name: "Who owes what" })).toBeVisible();
  expect(within(facts).getByRole("region", { name: "Tied to" })).toHaveTextContent(
    "Raj Mehta, Dana Kim",
  );

  await user.click(bar);
  expect(screen.queryByRole("region", { name: "Who owes what" })).toBeNull();
});

it("lays the sections across the page's whole width, under the facts' bar, never in a column", async () => {
  await open(priya());

  const page = await screen.findByRole("region", { name: "The page" });
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect(bar.compareDocumentPosition(page) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  // The glance leads the sections, at the same width.
  const glance = screen.getByRole("region", { name: "At a glance" });
  expect(glance.parentElement).toBe(page.parentElement);
  for (let at: HTMLElement | null = page; at && at.tagName !== "MAIN"; at = at.parentElement)
    expect(at.className).not.toMatch(/grid-cols/);
});

it("R54: the arrows walk the facts' bar, its links once open, then each section key", async () => {
  const { user } = await open(
    priya({ owes: [], links_to: [{ path: "people/raj-mehta.md", name: "Raj Mehta" }] }),
  );
  await screen.findByRole("region", { name: "The page" });
  const bar = screen.getByRole("button", { name: /^On this page/ });

  (document.activeElement as HTMLElement | null)?.blur();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(bar);
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(fold("About them"));

  await user.keyboard("{ArrowUp}{Enter}{ArrowDown}");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Raj Mehta" }));
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(fold("About them"));
});

it("Who owes what shows the soonest three and the rest on Show 1 more", async () => {
  const { user } = await open(priya());

  await user.click(await screen.findByRole("button", { name: /^On this page/ }));
  const owes = await screen.findByRole("region", { name: "Who owes what" });
  expect(owes).toHaveTextContent("a reference call");
  expect(owes).not.toHaveTextContent("the order form");

  await user.click(within(owes).getByRole("button", { name: "Show 1 more" }));
  expect(owes).toHaveTextContent("the order form");
});

it("Who owes what's Show 1 more is a stop of the arrows, and its press keeps the keyboard's place", async () => {
  const { user } = await open(
    priya({ links_to: [{ path: "people/raj-mehta.md", name: "Raj Mehta" }] }),
  );
  const bar = await screen.findByRole("button", { name: /^On this page/ });
  await user.click(bar);
  const more = within(screen.getByRole("region", { name: "Who owes what" })).getByRole("button", {
    name: "Show 1 more",
  });

  bar.focus();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(more);
  // What it shows holds no stop, so the keyboard goes on to the next one.
  await user.keyboard("{Enter}");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Raj Mehta" }));
});

it("a page with no overview yet shows no glance and every row open", async () => {
  await open(priya({ overview: null }));

  await screen.findByRole("region", { name: "The page" });
  expect(screen.queryByRole("region", { name: "At a glance" })).toBeNull();
  for (const section of SECTIONS)
    expect(fold(section.heading)).toHaveAttribute("aria-expanded", "true");
});

it("R126 (D4): with no last touch in its top block, the head says the newest touch the page lists, never Never in touch", async () => {
  await open(priya());
  const head = screen.getByRole("heading", { level: 1, name: "Priya Shah" }).parentElement;
  expect(document.querySelector("main")?.textContent).not.toContain("Never in touch");
  expect(head?.parentElement?.textContent ?? "").toMatch(/Last in touch Oct 22/);
  expect(head?.parentElement?.textContent ?? "").not.toMatch(/\d{4}-\d{2}-\d{2}/);
});

it("a section the user opened stays open when the page is written again", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(priya());
  const { user } = await openIn(engine);
  await user.click(fold("Deals"));

  // Code writes the page's top block again (a Touches refresh): the same words, a new version.
  engine.rolodexPages.add(priya({ version: "v2" }));
  act(() => engine.rolodexChanged());

  await waitFor(() => expect(engine.rolodexPages.opened).toHaveLength(2));
  expect(fold("Deals")).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByText(/The pilot: negotiating, \$30,000/)).toBeVisible();
});

it("a page read open before its overview came keeps its rows open once it comes", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(priya({ overview: null }));
  await openIn(engine);
  expect(await screen.findByText(/The pilot: negotiating, \$30,000/)).toBeVisible();

  engine.rolodexPages.add(priya({ version: "v2" }));
  act(() => engine.rolodexChanged());

  expect(await screen.findByRole("region", { name: "At a glance" })).toBeVisible();
  for (const section of SECTIONS)
    expect(fold(section.heading)).toHaveAttribute("aria-expanded", "true");
});

it("two sections with one heading open one at a time", async () => {
  const errors = vi.spyOn(console, "error");
  const { user } = await open(
    priya({
      sections: [
        { heading: "Notes", preview: "first", markdown: "First notes." },
        { heading: "Notes", preview: "second", markdown: "Second notes." },
      ],
    }),
  );

  const [first, second] = screen.getAllByRole("button", { name: "Notes" });
  await user.click(first as HTMLElement);

  expect(screen.getByText("First notes.")).toBeVisible();
  expect(screen.queryByText("Second notes.")).toBeNull();
  expect(second).toHaveAttribute("aria-expanded", "false");
  expect(errors.mock.calls.filter((call) => String(call[0]).includes("same key"))).toEqual([]);
  errors.mockRestore();
});
