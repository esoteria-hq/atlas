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

it("leads with who they are and where it stands, whose move each point is, and Next", async () => {
  await open(priya({ owes: [] }));

  const glance = await screen.findByRole("region", { name: "At a glance" });
  expect(glance).toHaveTextContent(OVERVIEW.who);
  const stands = within(within(glance).getByRole("list", { name: "Where it stands" }))
    .getAllByRole("listitem")
    .map((point) => point.textContent);
  expect(stands).toEqual([
    `Your move: ${OVERVIEW.standing[0]?.text}`,
    `Waiting on them: ${OVERVIEW.standing[1]?.text}`,
    OVERVIEW.standing[2]?.text,
  ]);
  expect(glance).toHaveTextContent(`Next: ${OVERVIEW.next}`);
  expect(screen.queryByRole("button", { name: "Merge" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Draft a check-in" })).toBeNull();
  expect(screen.getByRole("button", { name: "Page history" })).toHaveAttribute(
    "data-variant",
    "quiet",
  );
  expect(screen.queryByRole("button", { name: /^On this page/ })).toBeNull();
});

it("says what the user owes once: above, never again as the overview's Next", async () => {
  await open(priya());

  expect(await screen.findByRole("region", { name: "Now" })).toHaveTextContent("Send pricing");
  expect(screen.getByRole("region", { name: "At a glance" })).not.toHaveTextContent("Next:");
});

it("is one page with no tabs: its words open, and its touches on the line of days", async () => {
  await open(priya());

  expect(await screen.findByRole("heading", { level: 2, name: "Deals" })).toBeVisible();
  expect(screen.getByText("The pilot: negotiating, $30,000, closing in November.")).toBeVisible();
  expect(screen.queryByRole("tablist")).toBeNull();
  expect(screen.queryByRole("heading", { name: /^Touches/ })).toBeNull();
  expect(line()).toBeVisible();
});

it("highlights mutual, multi-hop, and intro connections in plain language", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(
    priya({
      entry: entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        title: "VP Sales",
        company: "companies/northwind.md",
        company_name: "Northwind",
        last_touch: "2026-10-20",
        tab: "clients",
        emails: ["priya@northwind.com"],
      }),
      connections: [
        {
          kind: "mutual",
          via: [{ path: "people/raj-mehta.md", name: "Raj Mehta" }],
          reason: "Raj advised Northwind on enterprise pilots.",
        },
        {
          kind: "path",
          via: [
            { path: "people/marcus-lee.md", name: "Marcus Lee" },
            { path: "people/sam-cole.md", name: "Sam Cole" },
          ],
          reason: "Sam co-spoke with Priya at OpsConf.",
        },
        {
          kind: "intro",
          via: [{ path: "people/nadia-chen.md", name: "Nadia Chen" }],
          reason: "Nadia leads seed investing at Signal Fund.",
        },
      ],
    }),
  );
  const { user } = await openIn(engine);

  const rail = await screen.findByRole("region", { name: "What Atlas knows about Priya" });
  expect(within(rail).getByRole("region", { name: "How you're connected" })).toHaveTextContent(
    "You both know Raj Mehta",
  );
  expect(within(rail).getByRole("region", { name: "How you're connected" })).toHaveTextContent(
    "Connected via Marcus Lee→Sam Cole",
  );
  expect(
    within(rail).getByRole("region", { name: "Who Priya can connect you to" }),
  ).toHaveTextContent("Nadia Chen");
  expect(rail.textContent).not.toMatch(/2nd degree|3rd degree/i);

  await user.click(within(rail).getByRole("button", { name: "Ask Priya for an intro" }));
  expect((await engine.nextRun()).prompt).toContain(
    "Ask Priya Shah to introduce me to Nadia Chen.",
  );
});

it("draws no ask cue and no repetitive top line when nothing urgent waits", async () => {
  await open(priya({ sections: SECTIONS.slice(0, 2), owes: [] }));
  await screen.findByRole("region", { name: "At a glance" });
  expect(screen.queryByText("Atlas keeps this page from every touch.")).toBeNull();
  expect(screen.queryByRole("button", { name: /^Fix Priya's page/ })).toBeNull();
  expect(document.querySelectorAll("[data-ask-cue]")).toHaveLength(0);
});

const line = () => screen.getByRole("region", { name: "Timeline with Priya" });

it("puts every touch on the line of days, the newest open, and another opens on a press", async () => {
  const { user } = await open(priya({ owes: [] }));

  expect(
    within(line())
      .getAllByRole("button")
      .map((mark) => mark.getAttribute("aria-label")),
  ).toEqual([
    "Sep 29: First reply to your intro.",
    "Oct 3: The Northwind kickoff.",
    "Yesterday: She shared the pilot's goals.",
    "Oct 18: Security review with Raj.",
    "Oct 22: She asked for pricing by Friday.",
  ]);
  const newest = within(line()).getByRole("button", { pressed: true });
  expect(newest).toHaveAccessibleName(/^Oct 22/);

  const kickoff = within(line()).getByRole("button", { name: /kickoff/ });
  await user.click(kickoff);
  expect(kickoff).toHaveAttribute("aria-pressed", "true");
  expect(newest).toHaveAttribute("aria-pressed", "false");
  expect(within(line()).getByText("The Northwind kickoff.", { selector: "p" })).toBeVisible();
});

it("the arrows walk the line of days, and Return opens the mark they rest on", async () => {
  const { user } = await open(priya({ owes: [] }));
  const marks = within(line()).getAllByRole("button");

  marks[0]?.focus();
  await user.keyboard("{ArrowRight}");
  expect(document.activeElement).toBe(marks[1]);
  await user.keyboard("{Enter}");
  expect(marks[1]).toHaveAttribute("aria-pressed", "true");
});

it("a touch's account, the user's own mailbox, is words, never a link to write to it", async () => {
  await open(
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

  expect(line()).toHaveTextContent(/last from Priya Shah · dana@verification\.example/);
  expect(screen.queryByRole("link", { name: "dana@verification.example" })).toBeNull();
});

it("a touches section holding a line with no day keeps its own words, so nothing is dropped", async () => {
  await open(
    priya({
      owes: [],
      sections: [
        {
          heading: "Touches",
          preview: null,
          markdown: "- 2026-10-22 · email · Pricing.\n- They met in Oslo once.",
        },
      ],
    }),
  );

  expect(screen.getByRole("heading", { level: 2, name: "Touches" })).toBeVisible();
  expect(screen.getByText("They met in Oslo once.")).toBeVisible();
});

it("says that they wait, what is owed and the pages tied to theirs, each once", async () => {
  await open(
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
  const now = screen.getByRole("region", { name: "Now" });
  expect(now).toHaveTextContent("Waiting for your reply");
  expect(now).toHaveTextContent("Send pricing");
  expect(screen.getByRole("region", { name: "Also on this page" })).toHaveTextContent(
    "RMRaj MehtaDKDana Kim",
  );
});

it("what is owed stands side by side at now, all of it, the user's own and the soonest first", async () => {
  await open(priya());

  const now = await screen.findByRole("region", { name: "Now" });
  expect(
    within(now)
      .getAllByRole("listitem")
      .map((tile) => tile.querySelector("[data-content]")?.textContent),
  ).toEqual(["A reference call", "Send pricing", "The order form", "The security review"]);
  expect(within(now).getByText("They owe you, due Oct 28")).toBeVisible();
});

it("a page with no overview yet shows open sections and commitments directly", async () => {
  await open(priya({ overview: null }));

  await screen.findByText("Priya runs the Northwind pilot and reports to their CEO.");
  const overview = screen.getByRole("main");
  expect(screen.queryByRole("region", { name: "At a glance" })).toBeNull();
  expect(within(overview).getByRole("region", { name: "Now" })).toHaveTextContent("Send pricing");
  expect(
    within(overview).getByText("Priya runs the Northwind pilot and reports to their CEO."),
  ).toBeVisible();
  expect(
    within(overview).getByText("The pilot: negotiating, $30,000, closing in November."),
  ).toBeVisible();
});

it("says no contact line in the head, and never No contact yet", async () => {
  await open(priya());
  const head = screen.getByRole("heading", { level: 1, name: "Priya Shah" }).parentElement;
  expect(document.querySelector("main")?.textContent).not.toContain("No contact yet");
  expect(head?.textContent ?? "").not.toMatch(/Last in touch/);
  expect(document.querySelector("main")?.textContent).not.toMatch(/\d{4}-\d{2}-\d{2}/);
});

it("the touch opened stays open when the page is written again", async () => {
  const engine = new FakeEngine();
  engine.rolodexPages.add(priya({ owes: [] }));
  const { user } = await openIn(engine);
  await user.click(within(line()).getByRole("button", { name: /kickoff/ }));

  engine.rolodexPages.add(priya({ owes: [], version: "v2" }));
  act(() => engine.rolodexChanged());

  await waitFor(() => expect(engine.rolodexPages.opened).toHaveLength(2));
  expect(within(line()).getByRole("button", { name: /kickoff/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

it("two sections with one heading render cleanly with unique keys", async () => {
  const errors = vi.spyOn(console, "error");
  await open(
    priya({
      sections: [
        { heading: "Notes", preview: "first", markdown: "First notes." },
        { heading: "Notes", preview: "second", markdown: "Second notes." },
      ],
    }),
  );

  expect(screen.getByText("First notes.")).toBeVisible();
  expect(screen.getByText("Second notes.")).toBeVisible();
  expect(errors.mock.calls.filter((call) => String(call[0]).includes("same key"))).toEqual([]);
  errors.mockRestore();
});

it("computes relative dates on the user's local calendar day, not UTC midnight", async () => {
  vi.setSystemTime(new Date("2026-10-23T17:00:00Z"));
  const engine = new FakeEngine();
  engine.rolodexPages.add(
    priya({
      entry: entryOf({
        path: "people/priya-shah.md",
        name: "Priya Shah",
        tab: "clients",
        emails: ["priya@northwind.com"],
        last_touch: "2026-10-23",
      }),
      owes: [{ who: "user", what: "send pricing", due: "2026-10-23", lapsed: false }],
      overview: null,
    }),
  );
  const window = await openMainWindow({
    engine,
    sources: {
      timeZone: async () => ({ name: "America/Los_Angeles", from: "this Mac" }),
    },
  });
  await railTo(window.user, "People");
  await window.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });

  await waitFor(() =>
    expect(screen.getByRole("main")).toHaveTextContent(/Send pricing.*Due today/),
  );
});
