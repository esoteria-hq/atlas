// A Rolodex page read short first
// (docs/adr/2026-11-07-a-rolodex-page-leads-with-a-short-overview.md).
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
  await railTo(window.user, "People");
  await window.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
  return window;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});

afterEach(() => vi.useRealTimers());

it("leads with At a glance: bold headings, Your move callout, Where it stands, and Next", async () => {
  await open(priya());

  const overview = await screen.findByRole("tabpanel", { name: "Overview" });
  expect(within(overview).getByRole("heading", { level: 2, name: "At a glance" })).toBeVisible();
  expect(overview).toHaveTextContent(OVERVIEW.who);
  expect(within(overview).getByRole("region", { name: "Your move" })).toHaveTextContent(
    OVERVIEW.standing[0]?.text ?? "",
  );
  expect(within(overview).getByRole("region", { name: "Waiting on them" })).toHaveTextContent(
    OVERVIEW.standing[1]?.text ?? "",
  );
  expect(within(overview).getByRole("region", { name: "Where it stands" })).toHaveTextContent(
    OVERVIEW.standing[2]?.text ?? "",
  );
  expect(overview).toHaveTextContent(`Next: ${OVERVIEW.next}`);
  expect(screen.queryByRole("button", { name: "Merge" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Draft a check-in" })).toBeNull();
  expect(screen.getByRole("button", { name: "Page history" })).toHaveAttribute(
    "data-variant",
    "quiet",
  );
  expect(screen.queryByRole("button", { name: /^On this page/ })).toBeNull();
});

it("organizes profile sections cleanly into History & touches and Details & notes tabs without dropdowns", async () => {
  const { user } = await open(priya());

  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
  const details = await screen.findByRole("tabpanel", { name: "Details & notes" });
  expect(within(details).getByRole("heading", { level: 2, name: "About them" })).toBeVisible();
  expect(within(details).getByRole("heading", { level: 2, name: "Deals" })).toBeVisible();
  expect(
    within(details).getByText("The pilot: negotiating, $30,000, closing in November."),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "Show the full page" })).toBeNull();
});

it("draws no ask cue and no repetitive top line when nothing urgent waits", async () => {
  await open(priya({ sections: SECTIONS.slice(0, 2), owes: [] }));
  await screen.findByRole("tabpanel", { name: "Overview" });
  expect(screen.queryByText("Atlas keeps this page from every touch.")).toBeNull();
  expect(screen.queryByRole("button", { name: /^Fix Priya's page/ })).toBeNull();
  expect(document.querySelectorAll("[data-ask-cue]")).toHaveLength(0);
});

it("shows the newest three touches open on History & touches, and all on Show all touches", async () => {
  const { user } = await open(priya());

  await user.click(screen.getByRole("tab", { name: "History & touches" }));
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

  await user.click(screen.getByRole("tab", { name: "History & touches" }));
  expect(screen.getByText(/last from Priya Shah · dana@verification\.example/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "dana@verification.example" })).toBeNull();
});

it("shows contact handles inline in the header and full facts open on Details & notes", async () => {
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

  expect(screen.getByRole("button", { name: "priya@northwind.com" })).toBeVisible();
  expect(screen.queryByRole("button", { name: /^On this page/ })).toBeNull();

  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
  const details = screen.getByRole("tabpanel", { name: "Details & notes" });
  expect(within(details).getByRole("region", { name: "Contact" })).toHaveTextContent(
    "Reached atpriya@northwind.com",
  );
  expect(within(details).getByRole("region", { name: "Who owes what" })).toBeVisible();
  expect(within(details).getByRole("region", { name: "Tied to" })).toHaveTextContent(
    "Raj Mehta, Dana Kim",
  );
});

it("Who owes what shows the soonest three on Details & notes and the rest on Show 1 more", async () => {
  const { user } = await open(priya());

  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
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
  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
  const more = within(screen.getByRole("region", { name: "Who owes what" })).getByRole("button", {
    name: "Show 1 more",
  });

  more.focus();
  await user.keyboard("{Enter}");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Raj Mehta" }));
});

it("a page with no overview yet shows open sections and commitments directly on Overview", async () => {
  await open(priya({ overview: null }));

  const overview = await screen.findByRole("tabpanel", { name: "Overview" });
  expect(screen.queryByRole("region", { name: "At a glance" })).toBeNull();
  expect(within(overview).getByRole("region", { name: "Who owes what" })).toBeVisible();
  expect(
    within(overview).getByText("Priya runs the Northwind pilot and reports to their CEO."),
  ).toBeVisible();
  expect(
    within(overview).getByText("The pilot: negotiating, $30,000, closing in November."),
  ).toBeVisible();
});

it("with no last touch in its top block, the head says the newest touch the page lists, never Never in touch", async () => {
  await open(priya());
  const head = screen.getByRole("heading", { level: 1, name: "Priya Shah" }).parentElement;
  expect(document.querySelector("main")?.textContent).not.toContain("Never in touch");
  expect(head?.parentElement?.textContent ?? "").toMatch(/Last in touch Oct 22/);
  expect(head?.parentElement?.textContent ?? "").not.toMatch(/\d{4}-\d{2}-\d{2}/);
});

it("the active tab stays selected when the page is written again", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(priya());
  const { user } = await openIn(engine);
  await user.click(screen.getByRole("tab", { name: "Details & notes" }));

  engine.rolodexPages.add(priya({ version: "v2" }));
  act(() => engine.rolodexChanged());

  await waitFor(() => expect(engine.rolodexPages.opened).toHaveLength(2));
  expect(screen.getByRole("tab", { name: "Details & notes" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  expect(screen.getByText(/The pilot: negotiating, \$30,000/)).toBeVisible();
});

it("two sections with one heading render cleanly with unique keys", async () => {
  const errors = vi.spyOn(console, "error");
  const { user } = await open(
    priya({
      sections: [
        { heading: "Notes", preview: "first", markdown: "First notes." },
        { heading: "Notes", preview: "second", markdown: "Second notes." },
      ],
    }),
  );

  await user.click(screen.getByRole("tab", { name: "Details & notes" }));
  expect(screen.getByText("First notes.")).toBeVisible();
  expect(screen.getByText("Second notes.")).toBeVisible();
  expect(errors.mock.calls.filter((call) => String(call[0]).includes("same key"))).toEqual([]);
  errors.mockRestore();
});
