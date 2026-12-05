// A person's and a company's Rolodex page (rolodex.page; .scratch/rolodex-wiki/spec.md, The app):
// the markdown Atlas wrote with its [[links]] opening the linked page in place and its source links
// opening the source note; the top block's facts around it; Fix asking Atlas on the page
// (page.ask on the Rolodex page); History with Undo, and its refusal said; a page opened by a
// handle from a meeting's people; and the page read again on rolodex.changed.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ApprovalCard, PageDeal } from "../../src/contract/generated";
import type { Served } from "../../src/renderer/api/source-map";
import { FakeEngine } from "./fake-engine";
import { FakePeople } from "./fake-people";
import { QUOTE_CARD } from "./fake-quotes";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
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

/** Opens Priya's page from the Rolodex, as the user does. */
async function openPriya(engine: FakeEngine, options: { served?: Served } = {}) {
  const page = await openMainWindow({ engine, ...options });
  await railTo(page.user, "Rolodex");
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
afterEach(() => vi.useRealTimers());

it("renders the page's markdown with its facts, and a [[link]] opens the linked page in place", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  expect(
    await screen.findByRole("heading", { level: 3, name: "Where things stand" }),
  ).toBeVisible();
  await user.click(screen.getByRole("button", { name: /^On this page/ }));
  const facts = screen.getByRole("region", { name: "On this page" });
  expect(facts).toHaveTextContent("priya@northwind.com");
  // R52: what they are is the head's to say, once.
  expect(facts).not.toHaveTextContent("Who they are");
  expect(facts).not.toHaveTextContent("Last in touch");
  expect(facts).toHaveTextContent("Left out of every draft: they asked not to be written to.");
  expect(facts).toHaveTextContent("VIP");
  expect(screen.getByRole("region", { name: "Who owes what" })).toHaveTextContent(
    "You: send pricing, due Oct 12",
  );
  // R52: Northwind is the company the head already names, so Tied to leaves it out.
  expect(screen.getByRole("region", { name: "Tied to" })).toHaveTextContent(
    /^Tied toRaj Mehta, Dana Kim$/,
  );
  // A link with words of its own says them.
  expect(screen.getByRole("link", { name: "their CEO" })).toBeVisible();

  await user.click(screen.getByRole("link", { name: "Raj Mehta" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Raj Mehta" })).toBeVisible();
  // And back through Raj's own link.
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

  const shown = await screen.findByRole("region", { name: "The page" });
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
  // Where the engine keeps the note is its own (live 2026-11-03 the drawer led with it).
  expect(within(note).queryByText(/raw\//)).toBeNull();
});

it("a company's page shows its deals, and its company link opens from a person", async () => {
  const engine = engineWithPages();
  const { user } = await openPriya(engine);

  // The company under her name in the head (Tied to names it too).
  const [inHead] = screen.getAllByRole("button", { name: "Northwind" });
  if (!inHead) throw new Error("no company under her name");
  await user.click(inHead);
  expect(await screen.findByRole("heading", { level: 1, name: "Northwind" })).toBeVisible();
  // A company's page names its sections as the company's, and its facts' bar sums up its deal.
  expect(await screen.findByRole("region", { name: "The company" })).toBeVisible();
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect(bar).toHaveAttribute("aria-expanded", "false");
  expect(bar).toHaveTextContent(/On this page\s*1 deal\s*Show$/);
  await user.click(bar);
  const deal = await screen.findByRole("region", { name: "Deal" });
  expect(deal).toHaveTextContent("Northwind pilot");
  expect(deal).toHaveTextContent("Negotiating (your CRM: Contract sent) · $48,000 · closes Oct 30");
  // A narrow column wraps the line, never before a dot: each dot holds to the words before it.
  expect(deal.textContent).toContain("Contract sent)\u00a0· $48,000\u00a0· closes Oct 30");
  // R52: what it is is the head's to say, once.
  expect(screen.getByRole("region", { name: "On this page" })).not.toHaveTextContent(
    "Who they are",
  );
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

/** The sample pages, with Northwind's deal written up on a page of its own and a topic. */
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
  await user.click(screen.getByRole("button", { name: /^On this page/ }));
  // The deal's page is linked from its name in Deals, not again under Tied to.
  expect(screen.queryByRole("region", { name: "Tied to" })).toBeNull();

  await user.click(
    within(await screen.findByRole("region", { name: "Deal" })).getByRole("button", {
      name: "Northwind pilot",
    }),
  );

  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
  expect(engine.rolodexPages.opened.at(-1)).toBe(PILOT_PATH);
  // The head names its company and what kind of page it is.
  expect(screen.getByRole("button", { name: "Northwind" })).toBeVisible();
  expect(screen.getByText("Deal", { exact: true })).toBeVisible();
  expect(await screen.findByRole("region", { name: "The deal" })).toBeVisible();
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect(bar).toHaveTextContent(
    /On this page\s*Negotiating · \$48,000 · closes Oct 30 · 1 person\s*Show$/,
  );
  await user.click(bar);
  const deal = screen.getByRole("region", { name: "Deal" });
  expect(deal).toHaveTextContent("CompanyNorthwind");
  expect(deal).toHaveTextContent("StageNegotiating (your CRM: Contract sent)");
  expect(deal).toHaveTextContent("Amount$48,000");
  expect(deal).toHaveTextContent("ClosesOct 30");
  expect(deal).toHaveTextContent("PeoplePriya Shah · VP Sales · priya@northwind.com");
  // Its company and its people are said once, in the deal, not again under Tied to.
  expect(screen.queryByRole("region", { name: "Tied to" })).toBeNull();

  await user.click(within(deal).getByRole("button", { name: "Northwind" }));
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
  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect(bar).toHaveTextContent(/On this page\s*2 people · 1 company · Tied to 1 page\s*Show$/);
  await user.click(bar);
  const topic = screen.getByRole("region", { name: "Topic" });
  expect(topic).toHaveTextContent("PeoplePriya Shah · VP Sales · priya@northwind.com");
  expect(within(topic).getByRole("button", { name: "Raj Mehta" })).toBeVisible();
  expect(topic).toHaveTextContent("CompaniesNorthwind");
  expect(within(topic).getByRole("button", { name: "Northwind" })).toBeVisible();

  await user.click(screen.getByRole("link", { name: "Northwind pilot" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
});

it("a company's Contact says how to reach it and who works there, and Tied to holds the rest", async () => {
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

  const bar = screen.getByRole("button", { name: /^On this page/ });
  expect(bar).toHaveTextContent(
    /On this page\s*northwind\.example · 2 people at Northwind · 1 deal · Tied to 1 person\s*Show$/,
  );
  await user.click(bar);
  const contact = screen.getByRole("region", { name: "Contact" });
  expect(contact).toHaveTextContent("Websitenorthwind.example");
  // The domain the website already says is not said again.
  expect(contact).toHaveTextContent("Email atnorthwind-logistics.example");
  expect(contact).toHaveTextContent("PeoplePriya Shah · VP Sales · priya@northwind.comOla Berg");
  expect(contact).toHaveTextContent("Page updated");
  // Her company's people are Contact's; Tied to keeps the pages tied to it otherwise.
  expect(screen.getByRole("region", { name: "Tied to" })).toHaveTextContent(/^Tied toRaj Mehta$/);
  await user.click(within(contact).getByRole("button", { name: "Priya Shah" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Priya Shah" })).toBeVisible();
});

it("the arrows walk a company's people through Show 2 more, and its press goes to the first it shows", async () => {
  const engine = engineWithPages();
  const names = ["Ada", "Ben", "Cy", "Dee", "Eve", "Fay", "Gus"].map((first) => `${first} Lane`);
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
  await user.click(screen.getByRole("button", { name: /^On this page/ }));
  const contact = screen.getByRole("region", { name: "Contact" });

  within(contact).getByRole("button", { name: "Eve Lane" }).focus();
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(within(contact).getByRole("button", { name: "Show 2 more" }));
  await user.keyboard("{Enter}");
  expect(document.activeElement).toBe(within(contact).getByRole("button", { name: "Fay Lane" }));
  await user.keyboard("{ArrowDown}");
  expect(document.activeElement).toBe(within(contact).getByRole("button", { name: "Gus Lane" }));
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

  await user.click(screen.getByRole("button", { name: "History" }));
  const history = await screen.findByRole("dialog", { name: "History" });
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

  // A change a later one touched is refused, and the drawer says why.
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

  await user.click(screen.getByRole("button", { name: "History" }));
  const history = await screen.findByRole("dialog", { name: "History" });
  const changes = await within(history).findByRole("list", { name: "Changes" });
  expect(within(changes).getAllByRole("listitem")).toHaveLength(50);

  await user.click(within(history).getByRole("button", { name: "Show older changes" }));

  await waitFor(() => expect(within(changes).getAllByRole("listitem")).toHaveLength(56));
  expect(within(changes).getAllByRole("listitem").at(-1)).toHaveTextContent("Change 1");
  expect(within(history).queryByRole("button", { name: "Show older changes" })).toBeNull();
});

it("the page's line prints no cue, its key still named Fix: the box at the foot invites (R52)", async () => {
  const engine = engineWithPages();
  await openPriya(engine, { served: { meetings: "engine" } });

  expect(await screen.findByRole("button", { name: /Fix Priya's page/ })).toBeInTheDocument();
  expect(document.querySelectorAll("[data-ask-cue]")).toHaveLength(0);
});

it("ESO-177: a step lapsed after weeks of quiet is never pushed: the line offers a check-in", async () => {
  // Seen 2026-11-17: a vendor last in touch 8 April still had "Next: name times for a scoping
  // call" with Do it on their page. NOW is 9 Oct; the engine says both steps have lapsed.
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
  await railTo(user, "Rolodex");
  await user.click(
    await within(await screen.findByRole("tabpanel")).findByRole("button", {
      name: /Jai Wadhwani/,
    }),
  );

  expect(
    await screen.findByText("Still open from then: name times for a scoping call.", {
      exact: false,
    }),
  ).toHaveTextContent("Quiet since Aug 8. Still open from then: name times for a scoping call.");
  expect(screen.queryByText(/^Next:/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Do it" })).toBeNull();
  expect(screen.getByRole("button", { name: "Draft a check-in" })).toBeInTheDocument();
});

it("Fix sends the user's words to Atlas on the Rolodex page", async () => {
  const engine = engineWithPages();
  engine.pageAsks.reply = "Changed: Priya is now Chief Revenue Officer.";
  const { user } = await openPriya(engine, { served: { meetings: "engine" } });

  // The head has no Fix key of its own (REDESIGN-R5 15.20): the line is the way in.
  expect(screen.queryByRole("button", { name: "Fix" })).toBeNull();
  await user.click(screen.getByRole("button", { name: /Fix Priya's page/ }));
  const box = screen.getByRole("textbox", {
    name: "Ask about Priya, or fix this page",
  });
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
  await screen.findByRole("heading", { level: 3, name: "Where things stand" });

  const priya = engine.rolodexPages.pages.get("people/priya-shah.md");
  if (priya) priya.body = priya.shown_body = "## Since the kickoff\n\nPricing sent.";
  act(() => engine.rolodexChanged());
  expect(await screen.findByRole("heading", { level: 3, name: "Since the kickoff" })).toBeVisible();
});

it("Remind me sets a reminder by the page's address", async () => {
  const engine = engineWithPages();
  const people = new FakePeople([]);
  const page = await openMainWindow({ engine, sources: people.reminderSources });
  await railTo(page.user, "Rolodex");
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
  expect(
    await within(search).findByRole("option", { name: /^Series A fundraise/ }),
  ).toHaveTextContent("Topic");
  await user.clear(within(search).getByRole("combobox", { name: "Search" }));
  await user.type(within(search).getByRole("combobox", { name: "Search" }), "Northwind pilot");
  const deal = await within(search).findByRole("option", { name: /^Northwind pilot/ });
  expect(deal).toHaveTextContent("Deal");
  await user.click(deal);

  expect(await screen.findByRole("heading", { level: 1, name: "Northwind pilot" })).toBeVisible();
  expect(engine.rolodexPages.opened.at(-1)).toBe(PILOT_PATH);
});

it("shows their page alone, never a card, however many drafts to them wait", async () => {
  // The user, 2026-11-07: a person's page is their page; a draft to them waits on Needs you.
  const engine = engineWithPages();
  const email = (id: string, subject: string, place?: "chat"): ApprovalCard => ({
    ...QUOTE_CARD,
    id,
    kind: "email.send",
    account: "rowan@example.com",
    summary: `Email to priya@northwind.com: ${subject}`,
    quote: null,
    click_only: false,
    yes_word: "Send",
    email: {
      to: ["priya@northwind.com"],
      cc: [],
      bcc: [],
      subject,
      body: "Hi Priya,\n\nHere it is.\n\nRowan",
      thread_id: null,
    },
    ...(place ? { place } : {}),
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
