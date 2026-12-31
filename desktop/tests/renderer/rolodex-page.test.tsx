// A person's and a company's Rolodex page (rolodex.page).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard, PageDeal } from "../../src/contract/generated";
import { clearUndo, runUndo } from "../../src/renderer/store/undo";
import type { TestServed as Served } from "./open-main-window";
import { FakeEngine } from "./fake-engine";
import { FakePeople } from "./fake-people";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo, statuses, reachBox } from "./open-main-window";
import { NOW } from "./people-fixtures";

const PRIYA = pageOf(
  entryOf({
    path: "people/priya-shah.md",
    name: "Priya Shah",
    title: "VP Sales",
    company: "companies/northwind.md",
    company_name: "Northwind",
    relationship: "client",
    tab: "clients",
    last_touch: "2026-10-08",
    user_owes: 1,
    left_out: "them",
    labels: ["VIP"],
    emails: ["priya@northwind.com"],
  }),
  {
    handles: ["priya@northwind.com"],
    owes: [{ who: "user", what: "send pricing", due: "2026-10-12", lapsed: false }],
    body: [
      "## Where things stand",
      "",
      "Met with [[people/raj-mehta]] at the Northwind kickoff, 3 Oct.",
      "Asked for pricing ([email, 8 Oct](../raw/2026/10/gm-18c2.md)).",
      "She reports to [[people/dana-kim|their CEO]].",
    ].join("\n"),
    links_to: [
      { path: "people/raj-mehta.md", name: "Raj Mehta" },
      { path: "people/dana-kim.md", name: "Dana Kim" },
    ],
    linked_from: [{ path: "companies/northwind.md", name: "Northwind" }],
  },
);
const RAJ = pageOf(entryOf({ path: "people/raj-mehta.md", name: "Raj Mehta", tab: "prospects" }), {
  body: "Raj works with [[people/priya-shah]].",
});
const NORTHWIND_PILOT = {
  name: "Northwind pilot",
  stage: "negotiating",
  crm_stage: "Contract sent",
  amount: 48000,
  currency: "USD",
  close: "2026-10-30",
  people: [{ path: "people/priya-shah.md", name: "Priya Shah" }],
  page: null,
} satisfies PageDeal;
const NORTHWIND = pageOf(
  entryOf({ path: "companies/northwind.md", name: "Northwind", relationship: "client" }),
  {
    deals: [NORTHWIND_PILOT],
    body: "A logistics company. [[people/priya-shah]] runs sales.",
  },
);

function engineWithPages(): FakeEngine {
  const engine = new FakeEngine();
  for (const page of [PRIYA, RAJ, NORTHWIND]) engine.rolodexPages.add(structuredClone(page));
  engine.rolodexPages.sources.set(
    "raw/2026/10/gm-18c2.md",
    "Email from Priya Shah, 8 Oct: **Could you send pricing by Friday?**",
  );
  return engine;
}

async function openPriya(engine: FakeEngine, options: { served?: Served } = {}) {
  const page = await openMainWindow({ engine, ...options });
  await railTo(page.user, "People");
  await page.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await screen.findByRole("heading", { level: 1, name: "Priya Shah" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  clearUndo();
});

it("renders the page's markdown with its facts, and a [[link]] opens the linked page in place", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  expect(
    await screen.findByRole("heading", { level: 2, name: "Where things stand" }),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "priya@northwind.com" })).toBeVisible();
  expect(screen.getByRole("link", { name: "their CEO" })).toBeVisible();

  const main = screen.getByRole("main");
  expect(main).not.toHaveTextContent("Who they are");
  expect(main).toHaveTextContent("Left out of every draft: Priya asked not to be written to.");
  expect(screen.getByText("VIP")).toBeVisible();
  const now = screen.getByRole("region", { name: "Now" });
  expect(now).toHaveTextContent("Send pricing, you owe thisDue Oct 12");
  // It waits at now, and only there.
  expect(screen.queryByRole("button", { name: /You owe/ })).toBeNull();
  expect(screen.getByRole("region", { name: "Also on this page" })).toHaveTextContent(
    /^Also on this pageRMRaj MehtaDKDana Kim$/,
  );
  expect(screen.queryByRole("tablist")).toBeNull();

  await user.click(screen.getByRole("link", { name: "Raj Mehta" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Raj Mehta" })).toBeVisible();
  await user.click(await screen.findByRole("link", { name: "Priya Shah" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
});

it("a link to a group page shows the group's words, never its brackets", async () => {
  const engine = engineWithPages();
  engine.rolodexPages.add(
    pageOf(PRIYA.entry, {
      body:
        "Sits on the [[groups/northwind-buying-committee|buying committee]] and the" +
        " [[groups/northwind-security-team]].",
    }),
  );
  await openPriya(engine);

  await screen.findByText(/Sits on the/);
  const shown = screen.getByRole("main");
  expect(shown).toHaveTextContent("Sits on the buying committee and the Northwind Security Team.");
  expect(within(shown).queryByRole("link", { name: /committee|Security/ })).toBeNull();
});

it("opens a source link's note beside the page", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  await user.click(await screen.findByRole("link", { name: "email, 8 Oct" }));
  const note = await screen.findByRole("dialog", { name: "Source" });
  expect(await within(note).findByText("Could you send pricing by Friday?")).toBeVisible();
  expect(engine.requests.find((r) => r.method === "rolodex.source")?.params).toEqual({
    path: "raw/2026/10/gm-18c2.md",
  });
  expect(within(note).queryByText(/raw\//)).toBeNull();
});

it("a company's page shows its deals, and its company link opens from a person", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  const [inHead] = screen.getAllByRole("button", { name: "Northwind" });
  if (!inHead) throw new Error("no company under her name");
  await user.click(inHead);
  expect(await screen.findByRole("heading", { level: 1, name: "Northwind" })).toBeVisible();
  const deal = await screen.findByRole("region", { name: "Northwind pilot" });
  expect(deal).toHaveTextContent("Negotiating (your CRM: Contract sent)Closes Oct 30");
  expect(deal).toHaveTextContent("$48,000 to earnif it closes");
  expect(screen.getByRole("button", { name: "Oct 30: Northwind pilot closes" })).toBeVisible();
  expect(screen.getByRole("main")).not.toHaveTextContent("Who they are");
  await user.click(within(deal).getByRole("button", { name: "Priya Shah" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
});

const PRIYA_LINK = { path: "people/priya-shah.md", name: "Priya Shah" };
const NORTHWIND_LINK = { path: "companies/northwind.md", name: "Northwind" };
const PILOT_PATH = "deals/northwind-pilot.md";
const PRIYA_THERE = { ...PRIYA_LINK, title: "VP Sales", handle: "priya@northwind.com" };
const PILOT_DEAL = { ...NORTHWIND_PILOT, page: PILOT_PATH };
const PILOT = pageOf(
  entryOf({
    path: PILOT_PATH,
    name: "Northwind pilot",
    company: NORTHWIND_LINK.path,
    company_name: "Northwind",
    deal: PILOT_DEAL,
    open_deal: {
      name: "Northwind pilot",
      amount: 48000,
      currency: "USD",
      stage: "negotiating",
      close: "2026-10-30",
      last_touch: null,
    },
    people: [PRIYA_LINK],
  }),
  {
    people: [PRIYA_THERE],
    companies: [NORTHWIND_LINK],
    body: "## Where it stands\n\n[[people/priya-shah]] asked for 50 seats; legal signs off.",
    links_to: [PRIYA_LINK, NORTHWIND_LINK],
  },
);
const FUNDRAISE = pageOf(
  entryOf({
    path: "topics/series-a-fundraise.md",
    name: "Series A fundraise",
    people: [PRIYA_LINK, { path: "people/raj-mehta.md", name: "Raj Mehta" }],
  }),
  {
    people: [
      PRIYA_THERE,
      { path: "people/raj-mehta.md", name: "Raj Mehta", title: null, handle: null },
    ],
    companies: [NORTHWIND_LINK],
    body: "Priya offered a reference call for [[deals/northwind-pilot]].",
    links_to: [{ path: PILOT_PATH, name: "Northwind pilot" }],
  },
);

function engineWithDealAndTopic(): FakeEngine {
  const engine = engineWithPages();
  engine.rolodexPages.add(
    pageOf(NORTHWIND.entry, {
      ...NORTHWIND,
      deals: [PILOT_DEAL],
      links_to: [{ path: PILOT_PATH, name: "Northwind pilot" }],
    }),
  );
  engine.rolodexPages.add(structuredClone(PILOT));
  engine.rolodexPages.add(structuredClone(FUNDRAISE));
  return engine;
}

it("a deal on its company's page opens the deal's page: its company, stage, amount, close and people", async () => {
  const engine = engineWithDealAndTopic();
  const { user } = await openPriya(engine);
  const [inHead] = screen.getAllByRole("button", { name: "Northwind" });
  if (!inHead) throw new Error("no company under her name");
  await user.click(inHead);
  await screen.findByRole("heading", { level: 1, name: "Northwind" });
  expect(screen.queryByRole("region", { name: "Also on this page" })).toBeNull();

  await user.click(
    within(await screen.findByRole("region", { name: "Northwind pilot" })).getByRole("button", {
      name: "Northwind pilot",
    }),
  );

  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
  expect(engine.rolodexPages.opened.at(-1)).toBe(PILOT_PATH);
  expect(screen.getByText("Deal", { exact: true })).toBeVisible();
  const deal = screen.getByRole("region", { name: "Northwind pilot" });
  expect(deal).toHaveTextContent("Negotiating (your CRM: Contract sent)Closes Oct 30");
  expect(deal).toHaveTextContent("$48,000 to earnif it closes");
  expect(screen.getByRole("region", { name: "People" })).toHaveTextContent(
    "PeoplePSPriya ShahVP Sales · priya@northwind.com",
  );
  expect(screen.queryByRole("region", { name: "Also on this page" })).toBeNull();

  await user.click(screen.getByRole("button", { name: "Northwind" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Northwind" })).toBeVisible();
});

it("a [[topics/…]] link opens the topic's page, with its people and companies, and its [[deals/…]] link the deal's", async () => {
  const engine = engineWithDealAndTopic();
  engine.rolodexPages.add(
    pageOf(PRIYA.entry, {
      handles: PRIYA.handles,
      body: "Helping with the [[topics/series-a-fundraise]].",
      links_to: [{ path: FUNDRAISE.entry.path, name: "Series A fundraise" }],
    }),
  );
  const { user } = await openPriya(engine);

  await user.click(await screen.findByRole("link", { name: "Series A fundraise" }));

  expect(
    await screen.findByRole("heading", { level: 1, name: "Series A fundraise" }),
  ).toBeVisible();
  expect(screen.getByText("Topic", { exact: true })).toBeVisible();
  const people = screen.getByRole("region", { name: "People" });
  expect(people).toHaveTextContent("PSPriya ShahVP Sales · priya@northwind.com");
  expect(within(people).getByRole("button", { name: "Raj Mehta" })).toBeVisible();
  const companies = screen.getByRole("region", { name: "Companies" });
  expect(within(companies).getByRole("button", { name: "Northwind" })).toBeVisible();

  await user.click(screen.getByRole("link", { name: "Northwind pilot" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
});

it("a company's Contact says how to reach it and who works there, and the pages also on it hold the rest", async () => {
  const engine = engineWithPages();
  engine.rolodexPages.add(
    pageOf(NORTHWIND.entry, {
      ...NORTHWIND,
      website: "https://northwind.example/",
      domains: ["northwind.example", "northwind-logistics.example"],
      people: [
        {
          path: "people/priya-shah.md",
          name: "Priya Shah",
          title: "VP Sales",
          handle: "priya@northwind.com",
        },
        { path: "people/ola-berg.md", name: "Ola Berg", title: null, handle: null },
      ],
      linked_from: [
        { path: "people/priya-shah.md", name: "Priya Shah" },
        { path: "people/raj-mehta.md", name: "Raj Mehta" },
      ],
    }),
  );
  const { user } = await openPriya(engine);
  const [inHead] = screen.getAllByRole("button", { name: "Northwind" });
  if (!inHead) throw new Error("no company under her name");
  await user.click(inHead);
  await screen.findByRole("heading", { level: 1, name: "Northwind" });

  expect(screen.getByRole("button", { name: "northwind.example" })).toBeVisible();
  expect(screen.getByRole("button", { name: "@northwind-logistics.example" })).toBeVisible();
  const details = screen.getByRole("region", { name: "People" });
  expect(details).toHaveTextContent("PSPriya ShahVP Sales · priya@northwind.comOBOla Berg");
  expect(screen.getByRole("button", { name: "Page history" }).title).toMatch(/^Page updated /);
  expect(screen.getByRole("region", { name: "Also on this page" })).toHaveTextContent(
    /^Also on this pageRMRaj Mehta$/,
  );
  await user.click(within(details).getByRole("button", { name: "Priya Shah" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
});

it("the arrows walk a company's people through Show 2 more, and its press goes to the first it shows", async () => {
  const engine = engineWithPages();
  const names = ["Ada", "Ben", "Cy", "Dee", "Eve", "Fay", "Gus", "Hal", "Ivy", "Jo", "Kit"].map(
    (first) => `${first} Lane`,
  );
  engine.rolodexPages.add(
    pageOf(NORTHWIND.entry, {
      ...NORTHWIND,
      people: names.map((name) => ({
        path: `people/${name.toLowerCase().replace(" ", "-")}.md`,
        name,
        title: null,
        handle: null,
      })),
    }),
  );
  const { user } = await openPriya(engine);
  const [inHead] = screen.getAllByRole("button", { name: "Northwind" });
  if (!inHead) throw new Error("no company under her name");
  await user.click(inHead);
  await screen.findByRole("heading", { level: 1, name: "Northwind" });
  const details = screen.getByRole("region", { name: "People" });

  within(details).getByRole("button", { name: "Ivy Lane" }).focus();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(within(details).getByRole("button", { name: "Show 2 more" }));
  await user.keyboard("{Enter}");
  expect(document.activeElement).toBe(within(details).getByRole("button", { name: "Jo Lane" }));
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(within(details).getByRole("button", { name: "Kit Lane" }));
});

it("lists the page's History, and Undo asks the engine to undo that change", async () => {
  const engine = engineWithPages();
  engine.rolodexPages.changes = [
    {
      id: "c2",
      at: "2026-10-09T08:00:00+00:00",
      by: "user",
      why: "Priya is VP Sales now",
      paths: ["people/priya-shah.md"],
    },
    {
      id: "c1",
      at: "2026-10-01T08:00:00+00:00",
      by: "atlas",
      why: "Read the kickoff thread",
      paths: ["people/priya-shah.md", "companies/northwind.md"],
    },
  ];
  engine.rolodexPages.touchedSince.add("c1");
  const { user } = await openPriya(engine);

  await user.click(screen.getByRole("button", { name: "Page history" }));
  const history = await screen.findByRole("dialog", { name: "Page history" });
  const changes = await within(history).findByRole("list", { name: "Changes" });
  expect(
    within(changes)
      .getAllByRole("listitem")
      .map((row) => row.textContent),
  ).toEqual([
    expect.stringContaining("Priya is VP Sales nowYou, today"),
    expect.stringContaining("Read the kickoff threadAtlas, Oct 1"),
  ]);

  await user.click(within(history).getByRole("button", { name: "Undo: Priya is VP Sales now" }));
  await waitFor(() => expect(engine.rolodexPages.undone).toEqual(["c2"]));

  await user.click(
    await within(history).findByRole("button", { name: "Undo: Read the kickoff thread" }),
  );
  expect(await within(history).findByRole("alert")).toHaveTextContent(
    "Atlas couldn't undo that change. A later change touched the same page; undo that one first.",
  );
  expect(engine.rolodexPages.undone).toEqual(["c2"]);
});

it("History shows the page's older changes past its newest fifty when asked", async () => {
  const engine = engineWithPages();
  engine.rolodexPages.changes = Array.from({ length: 56 }, (_, i) => ({
    id: `c${56 - i}`,
    at: "2026-10-09T08:00:00+00:00",
    by: "atlas" as const,
    why: `Change ${56 - i}`,
    paths: ["people/priya-shah.md"],
  }));
  const { user } = await openPriya(engine);

  await user.click(screen.getByRole("button", { name: "Page history" }));
  const history = await screen.findByRole("dialog", { name: "Page history" });
  const changes = await within(history).findByRole("list", { name: "Changes" });
  expect(within(changes).getAllByRole("listitem")).toHaveLength(50);

  await user.click(within(history).getByRole("button", { name: "Show older changes" }));

  await waitFor(() => expect(within(changes).getAllByRole("listitem")).toHaveLength(56));
  expect(within(changes).getAllByRole("listitem").at(-1)).toHaveTextContent("Change 1");
  expect(within(history).queryByRole("button", { name: "Show older changes" })).toBeNull();
});

it("the page's line prints no cue and omits repetitive top status: the box at the foot invites", async () => {
  const engine = engineWithPages();
  await openPriya(engine, { served: { meetings: "engine" } });

  expect(await reachBox("Ask about Priya, or fix this page")).toBeInTheDocument();
  expect(document.querySelectorAll("[data-ask-cue]")).toHaveLength(0);
});

it("a step lapsed after weeks of quiet is never pushed: Say row offers Draft a check-in without header clutter or a redundant orb block", async () => {
  const engine = engineWithPages();
  engine.rolodexPages.add(
    pageOf(
      entryOf({
        path: "people/jai-wadhwani.md",
        name: "Jai Wadhwani",
        relationship: "vendor",
        tab: "vendors",
        last_touch: "2026-08-08",
        waiting_on_user: true,
        user_owes: 1,
      }),
      {
        owes: [
          { who: "user", what: "Name times for a scoping call", due: null, lapsed: true },
          { who: "them", what: "a ballpark estimate", due: null, lapsed: true },
        ],
      },
    ),
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, "People");
  await user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", {
      name: /Jai Wadhwani/,
    }),
  );

  expect(
    await within(await screen.findByRole("group", { name: "Things to say" })).findByRole("button", {
      name: "Draft a check-in",
    }),
  ).toBeVisible();
  // Offered there, and pushed nowhere else on the page.
  expect(screen.getAllByRole("button", { name: "Draft a check-in" })).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Merge" })).toBeNull();
  expect(screen.queryByText(/Still open from then:/)).toBeNull();
  expect(screen.queryByText(/^Next:/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Do it" })).toBeNull();
});

it("the bottom ask box sends the user's words to Atlas on the Rolodex page", async () => {
  const engine = engineWithPages();
  engine.pageAsks.reply = "Changed: Priya is now Chief Revenue Officer.";
  const { user } = await openPriya(engine, { served: { meetings: "engine" } });

  expect(screen.queryByRole("button", { name: "Fix" })).toBeNull();
  const box = await reachBox("Ask about Priya, or fix this page");
  await user.click(box);
  expect(box).toHaveFocus();
  await user.type(box, "She is CRO now{Enter}");

  expect(
    await within(screen.getByRole("region", { name: "Answers on this page" })).findByText(
      "Changed: Priya is now Chief Revenue Officer.",
    ),
  ).toBeVisible();
  expect(engine.requests.find((r) => r.method === "page.ask")?.params).toEqual({
    page: { kind: "rolodex", id: "people/priya-shah.md" },
    text: "She is CRO now",
  });
});

it("shows a page written about the user said to them, as the engine shows it", async () => {
  const engine = engineWithPages();
  const priya = engine.rolodexPages.pages.get("people/priya-shah.md");
  if (priya) {
    priya.body = "Priya is the user's main contact. Whose move: the user's.";
    priya.shown_body = "Priya is your main contact. Whose move: yours.";
  }
  await openPriya(engine);

  expect(await screen.findByText("Priya is your main contact. Whose move: yours.")).toBeVisible();
  expect(screen.queryByText(/the user/)).toBeNull();
});

it("reads the page again when the engine says the Rolodex changed", async () => {
  const engine = engineWithPages();
  await openPriya(engine);
  await screen.findByRole("heading", { level: 2, name: "Where things stand" });

  const priya = engine.rolodexPages.pages.get("people/priya-shah.md");
  if (priya) priya.body = priya.shown_body = "## Since the kickoff\n\nPricing sent.";
  act(() => engine.rolodexChanged());
  expect(await screen.findByRole("heading", { level: 2, name: "Since the kickoff" })).toBeVisible();
});

it("Remind me sets a reminder by the page's address without an Undo button, while ⌘Z cancels it", async () => {
  const engine = engineWithPages();
  const people = new FakePeople([]);
  const page = await openMainWindow({ engine, sources: people.reminderSources });
  await railTo(page.user, "People");
  await page.user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await page.user.click(await screen.findByRole("button", { name: "Remind me" }));
  const sheet = await screen.findByRole("dialog", { name: "Remind me about Priya" });
  await page.user.type(within(sheet).getByRole("textbox", { name: "What to do" }), "Call Priya");
  await page.user.click(within(sheet).getByRole("button", { name: "Set the reminder" }));
  await waitFor(() =>
    expect(people.calls).toEqual([
      expect.stringMatching(/^remind priya@northwind.com .* Call Priya$/),
    ]),
  );
  await waitFor(() =>
    expect(statuses().some((said) => said?.startsWith("Reminder set for "))).toBe(true),
  );
  expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();

  await act(() => runUndo());
  await waitFor(() => expect(people.calls.at(-1)).toBe("cancel reminder r1"));
});

it("a reminder stands on its day on the line, and its day is changed from there", async () => {
  const engine = engineWithPages();
  const people = new FakePeople([]);
  const { user } = await openMainWindow({ engine, sources: people.reminderSources });
  await railTo(user, "People");
  await user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await user.click(await screen.findByRole("button", { name: "Remind me" }));
  const sheet = await screen.findByRole("dialog", { name: "Remind me about Priya" });
  await user.type(within(sheet).getByRole("textbox", { name: "What to do" }), "Call Priya");
  await user.click(within(sheet).getByRole("button", { name: "Set the reminder" }));

  const line = screen.getByRole("region", { name: "Timeline with Priya" });
  const landed = await within(line).findByRole("button", { name: /: Call Priya$/ });
  await waitFor(() => expect(landed).toHaveFocus());
  await user.click(landed);
  await user.click(within(line).getByRole("button", { name: "Change the day" }));
  const change = await screen.findByRole("dialog", { name: "Remind me about Priya" });
  const what = within(change).getByRole("textbox", { name: "What to do" });
  expect(what).toHaveValue("Call Priya");
  await user.type(what, " back");
  await user.click(within(change).getByRole("button", { name: "Change the reminder" }));

  await waitFor(() =>
    expect(people.calls).toEqual([
      expect.stringMatching(/ Call Priya$/),
      expect.stringMatching(/ Call Priya back$/),
      "cancel reminder r1",
    ]),
  );
  await user.click(await within(line).findByRole("button", { name: /: Call Priya back$/ }));
  await user.click(within(line).getByRole("button", { name: "Cancel the reminder" }));
  await waitFor(() => expect(people.calls.at(-1)).toBe("cancel reminder r2"));
});

it("a window opened as a reminder lands keeps the focus, and its words are not picked to be typed over", async () => {
  const people = new FakePeople([]);
  const { user } = await openMainWindow({
    engine: engineWithPages(),
    sources: people.reminderSources,
  });
  await railTo(user, "People");
  await user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await user.click(await screen.findByRole("button", { name: "Remind me" }));
  const sheet = await screen.findByRole("dialog", { name: "Remind me about Priya" });
  await user.type(within(sheet).getByRole("textbox", { name: "What to do" }), "Call Priya");
  await user.click(within(sheet).getByRole("button", { name: "Set the reminder" }));
  await waitFor(() => expect(sheet).not.toBeInTheDocument());

  // At once, before the page has taken the user to where it stands.
  const line = screen.getByRole("region", { name: "Timeline with Priya" });
  fireEvent.click(within(line).getByRole("button", { name: /: Call Priya$/ }));
  fireEvent.click(within(line).getByRole("button", { name: "Change the day" }));
  const change = screen.getByRole("dialog", { name: "Remind me about Priya" });
  const what = within(change).getByRole<HTMLInputElement>("textbox", { name: "What to do" });
  what.focus();
  what.setSelectionRange(10, 10);
  await new Promise((done) => setTimeout(done, 120));
  expect(what).toHaveFocus();
  expect([what.selectionStart, what.selectionEnd]).toEqual([10, 10]);
});

it("a reminder carried by the hand says the day it is over, and Escape puts it back and stays", async () => {
  const engine = engineWithPages();
  const people = new FakePeople([]);
  const { user } = await openMainWindow({ engine, sources: people.reminderSources });
  await railTo(user, "People");
  await user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", { name: /Priya Shah/ }),
  );
  await user.click(await screen.findByRole("button", { name: "Remind me" }));
  const sheet = await screen.findByRole("dialog", { name: "Remind me about Priya" });
  await user.type(within(sheet).getByRole("textbox", { name: "What to do" }), "Call Priya");
  await user.click(within(sheet).getByRole("button", { name: "Set the reminder" }));
  const line = screen.getByRole("region", { name: "Timeline with Priya" });
  const bell = await within(line).findByRole("button", { name: /: Call Priya$/ });

  fireEvent.pointerDown(bell, { button: 0, clientX: 500 });
  fireEvent.pointerMove(window, { clientX: 700 });
  const said = bell.querySelector("em")?.textContent ?? "";
  expect(said).toMatch(/^\w{3} (Oct|Nov) \d+$/);
  // Its card says the same day.
  expect(line).toHaveTextContent(`${said.slice(4)} · in`);

  fireEvent.keyDown(document.body, { key: "Escape" });
  expect(bell.querySelector("em")).toBeNull();
  fireEvent.pointerUp(window, { clientX: 700 });
  expect(screen.getByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
  expect(people.calls).toHaveLength(1);

  fireEvent.pointerDown(bell, { button: 0, clientX: 500 });
  fireEvent.pointerMove(window, { clientX: 700 });
  fireEvent.pointerUp(window, { clientX: 700 });
  await waitFor(() =>
    expect(people.calls.slice(1)).toEqual([
      expect.stringMatching(/ Call Priya$/),
      "cancel reminder r1",
    ]),
  );
});

it("each part of what Atlas knows has a key that starts a fix in the page's own box", async () => {
  const { user } = await openPriya(engineWithPages());
  await screen.findByRole("heading", { level: 2, name: "Where things stand" });

  await user.click(screen.getByRole("button", { name: "Fix “Where things stand”" }));

  expect(document.activeElement).toBe(
    screen.getByPlaceholderText("Ask about Priya, or fix this page"),
  );
});

it("“Do it” beside what is owed hands it to Atlas", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  await user.click(
    await within(screen.getByRole("region", { name: "Now" })).findByRole("button", {
      name: "Do it",
    }),
  );
  expect((await engine.nextRun()).prompt).toBe(
    "send pricing (Priya Shah, People page people/priya-shah.md)",
  );
});

it("⌘K opens someone it knows by address on the page that holds the address", async () => {
  const engine = engineWithPages();
  const { user } = await openMainWindow({ engine });

  await user.keyboard("{Meta>}k{/Meta}");
  const search = await screen.findByRole("dialog", { name: "Search" });
  await user.type(within(search).getByRole("combobox", { name: "Search" }), "Priya");
  await user.click(await within(search).findByRole("option", { name: /Priya Shah/ }));

  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
  expect(engine.requests.find((r) => r.method === "rolodex.page")?.params).toEqual({
    handle: "priya@northwind.com",
  });
});

it("⌘K finds a deal's page and a topic's by name, each saying what it is, and opens it", async () => {
  const engine = engineWithDealAndTopic();
  const { user } = await openMainWindow({ engine });

  await user.keyboard("{Meta>}k{/Meta}");
  const search = await screen.findByRole("dialog", { name: "Search" });
  await user.type(within(search).getByRole("combobox", { name: "Search" }), "Series");
  const topic = await within(search).findByRole("option", { name: /^Series A fundraise/ });
  expect(topic).toHaveAttribute("data-group", "Topics");
  expect(within(search).getByText("Topics")).toBeVisible();
  await user.clear(within(search).getByRole("combobox", { name: "Search" }));
  await user.type(within(search).getByRole("combobox", { name: "Search" }), "Northwind pilot");
  const deal = await within(search).findByRole("option", { name: /^Northwind pilot/ });
  expect(deal).toHaveAttribute("data-group", "Deals");
  expect(within(search).getByText("Deals")).toBeVisible();
  await user.click(deal);

  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
  expect(engine.rolodexPages.opened.at(-1)).toBe(PILOT_PATH);
});

it("shows their page alone, never a card, however many drafts to them wait", async () => {
  const engine = engineWithPages();
  const email = (id: string, subject: string, place?: "chat"): ApprovalCard => ({
    id,
    session_id: "session-1",
    kind: "email.send",
    account: "rowan@example.com",
    summary: `Email to priya@northwind.com: ${subject}`,
    status: "pending",
    lifecycle: { status: "pending" },
    edited: false,
    body: {
      kind: "email.send",
      email: {
        to: ["priya@northwind.com"],
        cc: [],
        bcc: [],
        subject,
        body: "Hi Priya,\n\nHere it is.\n\nRowan",
        thread_id: null,
      },
    },
    proposed_at: NOW.getTime() / 1000,
    click_only: false,
    yes_word: "Send",
    no_word: "Discard",
    place: place ?? "approvals",
    category: "answer",
  });
  engine.cards.set("card-approvals", email("card-approvals", "Pricing"));
  engine.cards.set("card-chat", email("card-chat", "Kickoff notes", "chat"));

  await openPriya(engine);

  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
  expect(
    screen.queryByRole("region", { name: "Email to priya@northwind.com: Pricing" }),
  ).toBeNull();
  expect(
    screen.queryByRole("region", { name: "Email to priya@northwind.com: Kickoff notes" }),
  ).toBeNull();
  expect(screen.queryByText(/is drafted/)).toBeNull();
});
