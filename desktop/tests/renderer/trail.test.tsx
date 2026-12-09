// What Atlas did (ported from old Atlas TrailScreen.tsx), the statement behind Home's month line.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { FakeDocuments } from "./fake-documents";
import { type FakeRecord, FakeTrail } from "./fake-trail";
import { openMainWindow, railTo } from "./open-main-window";
import { searchTo } from "./open-main-window";

const NOW = new Date(2026, 9, 9, 9, 30);

const RECORDS: FakeRecord[] = [
  {
    id: "d:brief-fri",
    kind: "made",
    text: "Two renewals need you before noon",
    detail: "Morning brief · Acme's board meets at 2 pm.",
    from: "document:morning",
    link: { to: "document", id: "brief-fri" },
    hoursAgo: 3,
  },
  {
    id: "run:inbox-sweep:fri",
    kind: "did",
    text: "Read 14 new emails; 2 need you",
    detail: "Inbox sweep · 3 times",
    from: "inbox-sweep",
    inboxRun: { status: "success", count: 3 },
    hoursAgo: 1,
  },
  {
    id: "t:contoso",
    kind: "did",
    text: "Sent Elena the Q1 seat numbers",
    detail: "Contoso",
    from: "email_draft",
    out: true,
    by: { kind: "yes" },
    worth: {
      usd: 12_000,
      book: "grow",
      basis: "Contoso's Q1 expansion",
      how: "40 seats × $300",
      source: "Elena's email of Oct 2",
    },
    sent: { to: ["elena@contoso.com"], subject: "Q1 seats", body: "Hi Elena, 40 seats for Q1." },
    hoursAgo: 2,
  },
  {
    id: "l:region",
    kind: "learned",
    text: "You cover the Nordics",
    detail: "You told Atlas",
    from: "memory",
    link: { to: "memory", tab: "you" },
    hoursAgo: 20,
  },
  {
    id: "t:recap",
    kind: "did",
    text: "Sent your team the week's numbers",
    from: "cron:friday-recap",
    out: true,
    by: { kind: "routine", name: "Friday recap" },
    worth: "answer",
    hoursAgo: 21,
  },
  {
    id: "d:review",
    kind: "made",
    text: "Week 41 review",
    detail: "Weekly review · Two deals moved.",
    from: "document:weekly",
    link: { to: "document", id: "review-41" },
    hoursAgo: 22,
  },
];

const TALLY: Partial<AtlasSources> = {
  tally: async () => ({ grow: 31_200, save: 22_500, answers: 14 }),
  financial: async () => ({
    month: "2026-10",
    in_play: [
      { book: "grow", currency: "USD", amount_cents: 3_120_000 },
      { book: "save", currency: "USD", amount_cents: 2_250_000 },
    ],
    realized: [],
  }),
};

const list = () => screen.getByRole("region", { name: /^Activity: / });
const rows = () =>
  within(list())
    .getAllByRole("button")
    .filter((b) => b.textContent !== "Written for you")
    .map((b) => b.textContent);

async function openTrail(trail: FakeTrail, more: Partial<AtlasSources> = {}) {
  const documents = new FakeDocuments(
    [
      { id: "brief-fri", kind: "morning", title: "Two renewals need you before noon", hoursAgo: 3 },
      { id: "review-41", kind: "routine", title: "Week 41 review", hoursAgo: 22 },
    ],
    NOW,
  );
  const page = await openMainWindow({
    sources: { ...documents.sources, ...trail.sources, ...more },
  });
  await searchTo(page.user, "Activity");
  await screen.findByRole("heading", { level: 1, name: "Activity" });
  return page;
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("What Atlas did", () => {
  it("leads each day with what Atlas did in your name, then what it wrote, its housekeeping folded", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));

    expect(
      await screen.findByText(
        "This month Atlas acted in your name 2 times: 1 on your yes and 1 by your Friday recap routine.",
      ),
    ).toBeInTheDocument();
    expect(
      within(list())
        .getAllByRole("heading", { level: 2 })
        .map((h) => h.textContent),
    ).toEqual(["Today", "Yesterday"]);
    expect(rows()).toEqual([
      "Sent Elena the Q1 seat numbersActionOn your yes · ContosoGrow: $12,0007:30 am",
      "Two renewals need you before noonWritten6:30 am",
      "Behind the scenes · 1",
      "Sent your team the week's numbersActionBy your Friday recap routine12:30 pm",
      "Week 41 reviewWritten11:30 am",
      "Behind the scenes · 1",
    ]);
    expect(within(list()).queryByText("In play")).toBeNull();
    expect(
      within(list()).getByRole("button", { name: /^Two renewals need you before noon/ }),
    ).toHaveAccessibleDescription(/^Morning brief · Acme's board meets at 2 pm\., \d{1,2}:\d{2}/);
    expect(within(list()).getAllByRole("heading", { level: 3 })[0]).toHaveTextContent(
      /^Written for you$/,
    );
    const [door] = within(list()).getAllByRole("button", { name: "Written for you" });
    if (door) await user.click(door);
    expect(await screen.findByRole("heading", { level: 1, name: "Documents" })).toBeVisible();
  });

  it("a priced row's figure is a label at its right end, with no key inside the row", async () => {
    const financial = {
      status: "assessed",
      revision: 1,
      assessed_revision: 1,
      eligible: true,
      category: "grow" as const,
      amount_cents: 4_000_000,
      currency: "USD",
      cadence: null,
      outcome_id: "acme-pilot",
      aggregate_cents: null,
      remaining_cents: null,
      error: null,
      assessment: {
        reason: "The pricing moves the proposal toward a signed contract.",
        goal: "Send Priya Shah at Acme the pricing for the Acme pilot so the proposal can move toward a signed contract",
        success_condition: "Acme signs.",
        sources: ["The proposal thread"],
        assumptions: [],
        uncertainty: "",
        calculation: "",
        relevance: "",
      },
    };
    const trail = new FakeTrail(
      [
        {
          id: "t:acme",
          kind: "did",
          text: "Emailed Priya Shah: Acme pilot: pricing",
          detail: "Acme",
          from: "email_draft",
          out: true,
          by: { kind: "yes" },
          financial,
          hoursAgo: 1,
        },
      ],
      NOW,
    );
    await openTrail(trail);

    const title = await within(list()).findByText("Emailed Priya Shah: Acme pilot: pricing");
    const row = title.closest("button") as HTMLElement;
    const figure = within(row).getByText("$40,000");
    expect(title.parentElement?.contains(figure)).toBe(false);
    expect(figure.closest("[data-row-money]")).toHaveTextContent(/Grow\s*\$40,000/);
    expect(row.querySelector("button, [role=button]")).toBeNull();
    expect(row).toHaveAccessibleDescription(/Grow \$40,000/);
  });

  it("a researched row with no figure ends in its time alone: no Answer on a row, and no line under its title", async () => {
    const trail = new FakeTrail(
      [
        {
          id: "t:priya",
          kind: "did",
          text: "Emailed Priya Shah: Acme pilot: security review",
          detail: "Acme",
          from: "email_draft",
          out: true,
          by: { kind: "yes" },
          financial: {
            status: "assessed",
            revision: 1,
            assessed_revision: 1,
            eligible: false,
            category: "answer" as const,
            amount_cents: null,
            currency: null,
            cadence: null,
            outcome_id: null,
            aggregate_cents: null,
            remaining_cents: null,
            error: null,
            assessment: null,
          },
          hoursAgo: 1,
        },
      ],
      NOW,
    );
    await openTrail(trail);

    const title = await within(list()).findByText(
      "Emailed Priya Shah: Acme pilot: security review",
    );
    expect(title).toBeInTheDocument();
    expect(within(list()).queryByText("Answer")).toBeNull();
    expect(rows()).toEqual([
      "Emailed Priya Shah: Acme pilot: security reviewActionOn your yes · Acme8:30 am",
    ]);
  });

  it("a row done in your name opens its receipt beside the list: as sent, its say-so, How?", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));
    const row = await screen.findByRole("button", { name: /^Sent Elena the Q1 seat numbers/ });
    await user.click(row);
    const receipt = screen.getByRole("article", { name: "Sent Elena the Q1 seat numbers" });
    expect(receipt).toHaveTextContent("Sent in your name");
    expect(receipt).toHaveTextContent("Authorized byOn your yes");
    expect(receipt).toHaveTextContent("Toelena@contoso.com");
    expect(receipt).toHaveTextContent("Q1 seatsHi Elena, 40 seats for Q1.");
    expect(row).toHaveAttribute("aria-current", "true");
    await user.click(within(receipt).getByRole("button", { name: "How?" }));
    expect(receipt).toHaveTextContent("Worked out40 seats × $300");

    await user.click(within(receipt).getByRole("button", { name: "Close the receipt" }));
    expect(screen.queryByRole("article")).toBeNull();
    expect(row).toHaveFocus();

    await user.click(row);
    expect(screen.getByRole("article", { name: "Sent Elena the Q1 seat numbers" })).toBeVisible();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("article")).toBeNull();
    expect(row).toHaveFocus();
  });

  it("groups and times each row on the user's own clock, not this computer's", async () => {
    // 9:30 am UTC is 10:30 pm in Auckland: yesterday's evening in UTC is still today there.
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW), {
      timeZone: async () => ({ name: "Pacific/Auckland", from: null }),
    });
    const row = await screen.findByRole("button", { name: /^Sent Elena the Q1 seat numbers/ });
    await waitFor(() => expect(row).toHaveTextContent("8:30 pm"));
    expect(
      within(list())
        .getAllByRole("heading", { level: 2 })
        .map((h) => h.textContent),
    ).toEqual(["Today"]);
    expect(
      screen.getByRole("button", { name: /^Sent your team the week's numbers/ }),
    ).toHaveTextContent("1:30 am");
    await user.click(row);
    expect(
      screen.getByRole("article", { name: "Sent Elena the Q1 seat numbers" }),
    ).toHaveTextContent("Fri Oct 9, 8:30 pm");
  });

  it("with nothing done in your name this month, the line says what today held", async () => {
    await openTrail(
      new FakeTrail(
        RECORDS.filter((r) => !r.out),
        NOW,
      ),
    );
    expect(
      await screen.findByText("Today Atlas took 1 action and made 1 document."),
    ).toBeInTheDocument();
  });

  it("the month's doors filter the list, and pressing one again shows everything", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW), TALLY);
    const grow = await screen.findByRole("button", { name: /^Grow/ });
    expect(grow).toHaveTextContent("$31,200");

    await user.click(grow);
    expect(grow).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("region", { name: "What makes up Grow" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: /^\d+ answers?$/ }));
    expect(rows()).toEqual([
      "Sent your team the week's numbersBy your Friday recap routine12:30 pm",
    ]);

    await user.click(screen.getByRole("button", { name: /^\d+ answers?$/ }));
    expect(rows()).toHaveLength(6);
  });

  it("shows no doors until the engine totals the month", async () => {
    await openTrail(new FakeTrail(RECORDS, NOW));
    await screen.findByText(/This month Atlas/);
    expect(screen.queryByRole("group", { name: "This month's doors" })).toBeNull();
  });

  it("Find reaches into the folded housekeeping, and Enter opens the one match", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));
    const find = await screen.findByRole("textbox", { name: "Find in Activity" });
    await user.type(find, "{Enter}");
    expect(screen.queryByRole("article")).toBeNull();

    await user.type(find, "nordics");
    await waitFor(() => expect(screen.getByText("1 record")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: /^You cover the Nordics/ })).toBeVisible();

    await user.clear(find);
    await user.type(find, "renewals");
    await waitFor(() => expect(screen.getByText("1 record")).toBeInTheDocument());
    await user.keyboard("{Enter}");
    expect(
      await screen.findByRole("article", { name: "Two renewals need you before noon" }),
    ).toBeInTheDocument();
  });

  it("Back from a document returns to the list on the door the rep picked", async () => {
    const records = RECORDS.map((r) =>
      r.id === "d:review" ? { ...r, worth: "answer" as const } : r,
    );
    const { user } = await openTrail(new FakeTrail(records, NOW), TALLY);
    await user.click(await screen.findByRole("button", { name: /^\d+ answers?$/ }));
    await user.click(screen.getByRole("button", { name: /^Week 41 review/ }));
    await screen.findByRole("article", { name: "Week 41 review" });

    await user.click(screen.getByRole("button", { name: "Back" }));

    expect(await screen.findByRole("button", { name: /^\d+ answers?$/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("Show earlier reads further back", async () => {
    const trail = new FakeTrail(RECORDS, NOW, 2);
    const { user } = await openTrail(trail);
    await screen.findByRole("button", { name: "Show earlier" });
    expect(within(list()).queryByText("Week 41 review")).toBeNull();

    while (screen.queryByRole("button", { name: "Show earlier" })) {
      await user.click(screen.getByRole("button", { name: "Show earlier" }));
      await waitFor(() =>
        expect(screen.queryByRole("button", { name: "Reading further back." })).toBeNull(),
      );
    }

    expect(await screen.findByText("Week 41 review")).toBeInTheDocument();
  });

  it("an inbox read opens its result in the list, and closing it goes back to its row", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));
    const fold = await screen.findByRole("button", {
      name: "Behind the scenes · 1",
      description: /^Read what.s new/,
    });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await user.click(fold);
    const run = screen.getByRole("button", { name: /^Read 14 new emails/ });
    expect(run).toHaveAttribute("aria-expanded", "false");

    await user.click(run);
    const result = screen.getByRole("region", { name: "Inbox read result" });
    expect(result).toHaveTextContent("StatusCompleted");
    expect(result).toHaveTextContent("Runs with this result3");

    await user.click(within(result).getByRole("button", { name: "Close inbox read result" }));
    expect(screen.queryByRole("region", { name: "Inbox read result" })).toBeNull();
    expect(screen.getByRole("button", { name: /^Read 14 new emails/ })).toHaveFocus();
  });

  it("when Atlas couldn't read part of it, it says what is missing", async () => {
    const trail = new FakeTrail(RECORDS, NOW);
    trail.unreadable = ["learned"];
    await openTrail(trail);

    expect(
      await screen.findByText(
        "Atlas couldn't read what Atlas learned just now; the rest is below.",
      ),
    ).toBeInTheDocument();
  });

  it("a record of something learned opens its Memory section", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));
    await user.click(
      await screen.findByRole("button", {
        name: "Behind the scenes · 1",
        description: /^Learned 1 thing/,
      }),
    );
    await user.click(screen.getByRole("button", { name: /^You cover the Nordics/ }));
    expect(await screen.findByRole("article", { name: "About you" })).toBeInTheDocument();
  });

  it("what Atlas learned of how much to bring is learned, not an action, and opens What Atlas brings you", async () => {
    const review: FakeRecord = {
      id: "lessons_review:1",
      kind: "learned",
      text: "Atlas went over what it brought this week: 1 lesson added",
      detail: "Added under Bring less or quietly: CI failure mail from GitHub: bring it quietly.",
      from: "lessons",
      link: { to: "settings", tab: "bringing" },
      hoursAgo: 1,
    };
    const { user } = await openTrail(new FakeTrail([review], NOW));

    expect(await screen.findByText("Nothing new today.")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", {
        name: "Behind the scenes · 1",
        description: /^Learned 1 thing/,
      }),
    );
    await user.click(screen.getByRole("button", { name: /^Atlas went over what it brought/ }));
    expect(
      await screen.findByRole("region", { name: "What Atlas brings you", hidden: true }),
    ).toBeInTheDocument();
  });

  it("the sidebar's Activity opens the page itself, with no side panel", async () => {
    const documents = new FakeDocuments([], NOW);
    const { user } = await openMainWindow({
      sources: { ...documents.sources, ...new FakeTrail(RECORDS, NOW).sources },
    });
    await railTo(user, "Activity");

    expect(await screen.findByRole("heading", { level: 1, name: "Activity" })).toBeVisible();
    expect(screen.queryByRole("complementary", { name: "Activity" })).toBeNull();
    const rail = within(screen.getByRole("navigation", { name: "Atlas" }));
    expect(rail.getByRole("button", { name: /account and settings/ })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const row = within(list()).getByRole("button", { name: /^Sent Elena the Q1 seat numbers/ });
    expect(row.querySelector(".bg-ink")).toBeNull();
    await user.click(row);
    expect(
      within(list()).getByRole("button", { name: /^Sent Elena the Q1 seat numbers/ }),
    ).toHaveAttribute("aria-current", "true");
  });

  it("filters between All, Actions, Written and Dismissed tabs without solid black icon fills", async () => {
    const { user } = await openTrail(new FakeTrail(RECORDS, NOW));
    expect(screen.getByRole("tab", { name: /^All/ })).toHaveAttribute("aria-selected", "true");

    await user.click(screen.getByRole("tab", { name: /^Actions/ }));
    expect(within(list()).getByRole("button", { name: /^Sent Elena/ })).toBeVisible();
    expect(within(list()).queryByRole("button", { name: /^Two renewals/ })).toBeNull();

    await user.click(screen.getByRole("tab", { name: /^Written/ }));
    expect(within(list()).getByRole("button", { name: /^Two renewals/ })).toBeVisible();
    expect(within(list()).queryByRole("button", { name: /^Sent Elena/ })).toBeNull();

    await user.click(screen.getByRole("tab", { name: /^Dismissed/ }));
    expect(await screen.findByText("Nothing dismissed.")).toBeVisible();
  });
});
