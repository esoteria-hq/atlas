// What Atlas did over the engine (`trail.list`, `trail.read`), as a packaged build reads it.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type {
  SourceHealth,
  TrailListParams,
  TrailRecord as WireRecord,
} from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { wireRecord } from "./fake-trail-engine";
import { openMainWindow, railTo, searchTo, actOf } from "./open-main-window";
import { engineDoes } from "./open-session";
import { row as rolodexRow, seconds } from "./rolodex-week";

const DANA = rolodexRow("Dana Kim", "dana@keelmarine.com", {
  company: "Keel Marine",
  relationship: "client",
  tab: "clients",
  last_touch_at: seconds(9, 8),
});

const HOUR = 3600;
const now = () => Date.now() / 1000;

function records(): WireRecord[] {
  return [
    wireRecord({
      id: "card:pilot",
      kind: "did",
      at: now() - HOUR,
      text: "Emailed Priya Shah: Pilot terms",
      origin: "email_draft",
      out: true,
      by: { kind: "yes", name: null },
      value: {
        deal_id: "deal-1",
        amount_cents: 4_000_000,
        currency: "USD",
        book: "grow",
        basis: "Acme pilot",
        how: "Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on 3 Oct",
        source: "HubSpot deal 18273645",
        by: "atlas",
      },
      sent: {
        to: ["Priya Shah"],
        subject: "Pilot terms",
        body: "Hi Priya,\n\nThe pilot terms:\n- 40 seats\n- 90 days\n\nBest, Dana",
      },
      link: { to: "session", id: "s-acme", tab: null },
      opens: { url: "https://mail.google.com/mail/#all/thread-1", app: "Gmail" },
      seen: false,
    }),
    wireRecord({
      id: "inbox:today:ok",
      kind: "did",
      at: now() - 2 * HOUR,
      text: "Read 14 emails and 1 meeting",
      detail: "Checked 2 times",
      origin: "inbox-sweep",
      by: { kind: "own", name: null },
      run: { status: "success", count: 2 },
    }),
    wireRecord({
      id: "file:territory",
      kind: "made",
      at: now() - 3 * HOUR,
      text: "territory.pdf",
      detail: "PDF · from “Territory research”",
      origin: "file",
      link: { to: "file", id: "territory", tab: null },
    }),
    wireRecord({
      id: "answer:old",
      kind: "did",
      at: now() - 30 * HOUR,
      text: "Answered “Who signs off on Acme's renewal?”",
      detail: "In chat",
      origin: "chat",
      by: { kind: "asked", name: null },
      answer: true,
      sent: { to: [], subject: null, body: "Priya does." },
    }),
  ];
}

async function openTrail(engine: FakeEngine) {
  const page = await openMainWindow({ engine });
  await searchTo(page.user, "What Atlas did");
  await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
  return page;
}

const list = () => screen.getByRole("region", { name: /^What Atlas did: / });

const LEARNED = "Learned how to do “Renewal account summary”";

function learned(more: Partial<WireRecord> = {}): WireRecord {
  return wireRecord({
    id: "card:learned",
    kind: "did",
    at: now() - HOUR,
    text: LEARNED,
    detail: "You asked for this before three renewal calls.",
    origin: "skill.save",
    by: { kind: "own", name: null },
    done_for_you: true,
    undo: "offered",
    ...more,
  });
}

async function openLearned(user: Awaited<ReturnType<typeof openTrail>>["user"]) {
  await user.click(await screen.findByRole("button", { name: /^Behind the scenes · 1/ }));
  await user.click(within(list()).getByRole("button", { name: new RegExp(`^${LEARNED}`) }));
  return screen.getByRole("article", { name: LEARNED });
}
const trailCalls = (engine: FakeEngine) =>
  engine.requests.filter((r) => r.method === "trail.list").map((r) => r.params as TrailListParams);

describe("What Atlas did, from the engine", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 9, 15, 12));
  });
  it("lists what the engine serves, and a row that went out opens its receipt", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    const { user } = await openTrail(engine);

    expect(
      await screen.findByText("This month Atlas acted in your name 1 time, every one on your yes."),
    ).toBeInTheDocument();
    const row = within(list()).getByRole("button", { name: /^Emailed Priya Shah: Pilot terms/ });
    expect(row).toHaveTextContent("On your yes");
    expect(row).toHaveTextContent("$40,000");

    await user.click(row);
    const receipt = screen.getByRole("article", { name: "Emailed Priya Shah: Pilot terms" });
    expect(receipt).toHaveTextContent("Sent in your name");
    expect(receipt).toHaveTextContent("ToPriya Shah");
    const said = within(receipt)
      .getAllByRole("paragraph")
      .map((p) => p.textContent);
    expect(said).toEqual(
      expect.arrayContaining([
        "Hi Priya,",
        "The pilot terms:\n- 40 seats\n- 90 days",
        "Best, Dana",
      ]),
    );
    expect(within(receipt).getByRole("link", { name: "Open in Gmail" })).toHaveAttribute(
      "href",
      "https://mail.google.com/mail/#all/thread-1",
    );
    await user.click(within(receipt).getByRole("button", { name: "How?" }));
    expect(receipt).toHaveTextContent("read from HubSpot deal 18273645");
  });

  it("folds How? before closing the receipt even while the Escape layers are updating", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      wireRecord({
        id: "card:pilot",
        kind: "did",
        at: now() - HOUR,
        text: "Sent the sample pilot terms",
        out: true,
        financial: {
          status: "assessed",
          revision: 1,
          assessed_revision: 1,
          eligible: true,
          category: "grow",
          amount_cents: 80_000,
          currency: "USD",
          cadence: "once",
          outcome_id: null,
          aggregate_cents: 80_000,
          remaining_cents: 80_000,
          error: null,
          assessment: {
            reason: "The sample pilot earns a fee.",
            goal: "Earn the pilot fee",
            success_condition: "The sample pilot is approved.",
            sources: [],
            assumptions: [],
            uncertainty: "",
            calculation: "$800",
            relevance: "",
          },
        },
      }),
    ];
    const { user } = await openTrail(engine);
    const row = await within(list()).findByRole("button", { name: "Sent the sample pilot terms" });
    await user.click(row);
    const receipt = screen.getByRole("article", { name: "Sent the sample pilot terms" });
    const how = within(receipt).getByRole("button", { name: "How?" });

    const holdLayerUpdate = (event: Event) => event.stopImmediatePropagation();
    document.addEventListener("dismissableLayer.update", holdLayerUpdate, true);
    try {
      await user.click(how);
      const hide = within(receipt).getByRole("button", { name: "Hide" });
      expect(hide).toHaveFocus();
      expect(within(receipt).getByText("Counts when")).toBeVisible();
      fireEvent.keyDown(hide, { key: "Escape" });
    } finally {
      document.removeEventListener("dismissableLayer.update", holdLayerUpdate, true);
    }

    expect(receipt).toBeVisible();
    expect(within(receipt).queryByText("Counts when")).toBeNull();
    expect(within(receipt).getByRole("button", { name: "How?" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(receipt).not.toBeInTheDocument();
    expect(row).toHaveFocus();
  });

  it("a done Rolodex delete opens its receipt, done for you, naming the pages it changed", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      wireRecord({
        id: "card:sam",
        kind: "did",
        at: now() - HOUR,
        text: "Deleted from your Rolodex: Sam Cole",
        origin: "tool.action",
        by: { kind: "yes", name: null },
        link: { to: "session", id: "s-acme", tab: null },
        done_for_you: true,
        changed: ["Acme", "Priya Shah"],
      }),
    ];
    const { user } = await openTrail(engine);

    await user.click(await screen.findByRole("button", { name: /^Behind the scenes · 1/ }));
    await user.click(
      within(list()).getByRole("button", { name: /^Deleted from your Rolodex: Sam Cole/ }),
    );

    const receipt = screen.getByRole("article", { name: "Deleted from your Rolodex: Sam Cole" });
    expect(receipt).toHaveTextContent("Done for you");
    expect(receipt).toHaveTextContent("Say-soOn your yes");
    expect(receipt).toHaveTextContent("Also changedAcme, Priya Shah");
    expect(receipt).not.toHaveTextContent("Sent in your name");
    expect(within(receipt).getByRole("button", { name: "Open the chat" })).toBeInTheDocument();
  });

  it("something Atlas learned on its own has an Undo, offered once, saying once what came of it", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [learned()];
    engine.trail.undoAnswer = {
      undone: true,
      said: "Atlas forgot how to do “Renewal account summary”.",
    };
    const { user } = await openTrail(engine);
    const receipt = await openLearned(user);
    expect(receipt).toHaveTextContent("Say-soOn its own");
    expect(receipt).toHaveTextContent("AboutYou asked for this before three renewal calls.");

    await user.click(within(receipt).getByRole("button", { name: "Undo" }));

    expect(engine.requests.find((r) => r.method === "trail.undo")?.params).toEqual({
      id: "card:learned",
    });
    const undone = screen.getByRole("article", { name: LEARNED });
    expect(await within(undone).findByText("Undone")).toBeInTheDocument();
    expect(
      within(undone).getAllByText("Atlas forgot how to do “Renewal account summary”."),
    ).toHaveLength(1);
    expect(within(undone).queryByRole("status")).not.toBeInTheDocument();
    expect(within(undone).queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("an Undo that changed nothing says why and stays offered", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [learned()];
    engine.trail.undoAnswer = {
      undone: false,
      said: "It changed since Atlas saved it, so Undo left it as it is.",
    };
    const { user } = await openTrail(engine);
    const receipt = await openLearned(user);

    await user.click(within(receipt).getByRole("button", { name: "Undo" }));

    expect(
      await within(receipt).findByText(
        "It changed since Atlas saved it, so Undo left it as it is.",
      ),
    ).toBeInTheDocument();
    expect(within(receipt).getByRole("button", { name: "Undo" })).toBeEnabled();
    expect(receipt).not.toHaveTextContent("Undone");
  });

  it("a record undone before shows it undone, with no Undo", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [learned({ undo: "undone" })];
    const { user } = await openTrail(engine);
    const receipt = await openLearned(user);

    expect(receipt).toHaveTextContent("Undone");
    expect(within(receipt).queryByRole("button", { name: "Undo" })).not.toBeInTheDocument();
  });

  it("an inbox read opens its run, and a published file opens beside the list", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    engine.publishedFiles.set("territory", {
      id: "territory",
      task_id: "t",
      session_id: "s-research",
      reply_id: null,
      name: "territory.pdf",
      kind: "pdf",
      media_type: "application/pdf",
      size: 3,
      digest: "d",
      created_at: now() - 3 * HOUR,
      source_path: null,
    });
    const { user } = await openTrail(engine);

    await user.click(
      await screen.findByRole("button", {
        name: "Behind the scenes · 1",
        description: /^Read what.s new/,
      }),
    );
    await user.click(screen.getByRole("button", { name: /^Read 14 emails and 1 meeting/ }));
    const run = screen.getByRole("region", { name: "Inbox read result" });
    expect(run).toHaveTextContent("StatusCompleted");
    expect(run).toHaveTextContent("Runs with this result2");

    await user.click(within(list()).getByRole("button", { name: /^territory\.pdf/ }));
    expect(await screen.findByRole("heading", { name: "territory.pdf" })).toBeInTheDocument();
  });

  it("Show earlier hands the engine its cursor, and Find asks the engine for its words", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    engine.trail.pageSize = 2;
    const { user } = await openTrail(engine);

    await user.click(await screen.findByRole("button", { name: "Show earlier" }));
    await waitFor(() =>
      expect(trailCalls(engine).at(-1)).toMatchObject({ before: expect.stringMatching(/\|/) }),
    );

    await user.type(screen.getByRole("textbox", { name: "Find in What Atlas did" }), "renewal");
    await waitFor(() =>
      expect(trailCalls(engine).some((params) => params.words === "renewal")).toBe(true),
    );
    expect(
      await within(list()).findByRole("button", { name: /^Answered “Who signs off/ }),
    ).toBeInTheDocument();
  });

  it("counts the whole month in the month line, not only the rows read so far", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 60 }, (_, n) =>
      wireRecord({
        id: `card:bulk-${n}`,
        kind: "did",
        at: now() - n * 60,
        text: `Emailed bulk${n}@example.com: Note`,
        origin: "email_draft",
        out: true,
        by: { kind: "yes", name: null },
      }),
    );
    const { user } = await openTrail(engine);

    const line = "This month Atlas acted in your name 60 times, every one on your yes.";
    expect(await screen.findByText(line)).toBeInTheDocument();
    expect(within(list()).getAllByRole("button", { name: /^Emailed bulk/ })).toHaveLength(50);

    await user.click(screen.getByRole("button", { name: "Show earlier" }));
    await within(list()).findByRole("button", { name: /^Emailed bulk59@/ });
    expect(screen.getByText(line)).toBeInTheDocument();
  });

  it("raises what the rep hasn't seen for the visit, and leaving tells the engine", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    const { user } = await openTrail(engine);
    const unseen = /^Emailed Priya Shah: Pilot terms, new$/;

    const unseenRow = await within(list()).findByRole("button", { name: unseen });
    expect(list().querySelectorAll(".raise")).toHaveLength(0);
    const title = unseenRow.querySelector("b");
    expect(title).toHaveClass("font-medium", "text-ink");
    const file = within(list()).getByRole("button", { name: /^territory\.pdf/ });
    expect(file.querySelector("b")).toHaveClass("font-normal", "text-ink-2");
    expect(file).toHaveTextContent("from “Territory research”");
    expect(file).not.toHaveTextContent("PDF");
    expect(file).toHaveAccessibleDescription(/^PDF · from “Territory research”, \d{1,2}:\d{2}/);
    expect(
      within(list()).getByRole("button", { name: /^territory\.pdf/ }),
    ).not.toHaveAccessibleName(/\(new\)/);
    expect(engine.trail.read).toEqual([]);

    await railTo(user, "Home");
    await waitFor(() => expect(engine.trail.read).toEqual(["card:pilot"]));

    await searchTo(user, "What Atlas did");
    await waitFor(() =>
      expect(
        within(list()).getByRole("button", { name: /^Emailed Priya Shah: Pilot terms/ }),
      ).not.toHaveAccessibleName(unseen),
    );
  });

  it("keeps a row raised through the visit however often the Trail is read again", async () => {
    const engine = new FakeEngine();
    engine.pages.follows = ["trail"];
    engine.trail.records = records();
    const { user } = await openTrail(engine);
    const unseen = /^Emailed Priya Shah: Pilot terms, new$/;
    await within(list()).findByRole("button", { name: unseen });

    for (const person of ["Sam", "Lee"]) {
      engine.trail.records = [
        wireRecord({
          id: `card:${person}`,
          kind: "did",
          at: now() - HOUR / 2,
          text: `Emailed ${person}: Renewal`,
          origin: "email_draft",
          out: true,
          by: { kind: "yes", name: null },
          seen: true,
        }),
        ...engine.trail.records,
      ];
      engine.pages.changed(["trail"]);
      await within(list()).findByRole("button", { name: new RegExp(`^Emailed ${person}`) });
      await engineDoes(() => undefined);
      expect(within(list()).getByRole("button", { name: unseen })).toBeInTheDocument();
    }
    expect(engine.trail.read).toEqual([]);

    await railTo(user, "Home");
    await waitFor(() => expect(engine.trail.read).toEqual(["card:pilot"]));
  });

  it("the arrows walk into, through and out of a raised run of unseen rows", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    const { user } = await openTrail(engine);
    const raised = await within(list()).findByRole("button", {
      name: /^Emailed Priya Shah: Pilot terms, new$/,
    });
    const stops = [...list().querySelectorAll<HTMLElement>("[data-roving]")];
    const at = stops.indexOf(raised);
    expect(at).toBeGreaterThanOrEqual(0);
    stops[0]?.focus();
    for (let i = 0; i < at; i++) await user.keyboard("{ArrowDown}");
    expect(raised).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(document.activeElement).toBe(stops[at + 1]);
  });

  it("behind the scenes sums the day's housekeeping in words with counts, and a result shows on Home", async () => {
    const engine = new FakeEngine();
    const minutesAgo = (n: number) => now() - n * 60;
    atlasWork(engine, "wingtip", {
      title: "Wingtip is hiring 40 sales reps",
      communication: "Wingtip posted 40 sales roles this week.",
    });
    const [sent, read] = records();
    if (!sent || !read) throw new Error("Expected today's email and inbox read");
    const page = (id: string, name: string, at: number) =>
      wireRecord({
        id: `rolodex:today:${id}`,
        kind: "learned",
        at,
        text: `Updated ${name}'s page`,
        detail: "In your Rolodex",
        origin: "rolodex",
      });
    engine.trail.records = [
      { ...sent, at: minutesAgo(1) },
      wireRecord({
        id: "result:wingtip",
        kind: "did",
        at: minutesAgo(2),
        text: "Wingtip is hiring 40 sales reps",
        origin: "atlas:event",
        by: { kind: "own", name: null },
        link: { to: "card", id: "wingtip", tab: null },
      }),
      wireRecord({
        id: "result:ci",
        kind: "did",
        at: minutesAgo(3),
        text: "Red CI on main",
        detail: "Checked the CI item: still red, so it stays open with the user.",
        origin: "atlas:check",
        by: { kind: "own", name: null },
      }),
      { ...read, at: minutesAgo(4) },
      page("tushar", "Tushar Vora", minutesAgo(5)),
      page("pranita", "Pranita Harpale", minutesAgo(6)),
      wireRecord({
        id: "rolodex:today:more",
        kind: "learned",
        at: minutesAgo(7),
        text: "Updated 140 more pages",
        detail: "Shivani V, Sam Lee, Raj Mehta and others",
        origin: "rolodex",
        covers: 140,
      }),
      wireRecord({
        id: "run:digest",
        kind: "did",
        at: minutesAgo(8),
        text: "Weekday unread mail digest",
        origin: "cron:digest",
        by: { kind: "routine", name: "mail digest" },
      }),
      ...["Prefers short answers", "Works Fridays", "Sells to CFOs"].map((text, n) =>
        wireRecord({
          id: `memory:${n}`,
          kind: "learned",
          at: minutesAgo(9 + n),
          text,
          origin: "memory",
        }),
      ),
    ];
    const { user } = await openMainWindow({ engine });

    const output = await screen.findByRole("region", { name: "Today" });
    expect(
      within(output).getByRole("button", { name: actOf("Wingtip is hiring 40 sales reps") }), // allow-word: rep
    ).toBeVisible();
    await railTo(user, "What Atlas did");
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });

    const behind = await within(list()).findByRole("button", { name: /^Behind the scenes · 10/ });
    expect(behind).toHaveAttribute("aria-expanded", "false");
    expect(behind).toHaveTextContent(/^Behind the scenes · 10$/);
    expect(behind).toHaveAccessibleDescription(
      "Kept 142 Rolodex pages up to date · Ran your mail digest routine · Checked 1 open item · " +
        "Looked into 1 thing on its own · Learned 3 things about how you work",
    );
    expect(behind.title).toMatch(/^Kept 142 Rolodex pages/);
    expect(behind).not.toHaveTextContent("Tushar");
    expect(behind).not.toHaveTextContent("Red CI");
    await user.click(behind);
    expect(
      within(list()).getByRole("button", { name: /^Updated Tushar Vora's page/ }),
    ).toBeVisible();
  });

  it("a row whose figure is $0 shows no figure", async () => {
    const engine = new FakeEngine();
    const [sent] = records();
    if (!sent?.value) throw new Error("Expected the email's figure");
    engine.trail.records = [
      {
        ...sent,
        id: "card:berlin",
        text: "Emailed Jonas Weber: Berlin pricing",
        value: { ...sent.value, amount_cents: 0 },
      },
    ];
    await openTrail(engine);
    const row = within(list()).getByRole("button", { name: /^Emailed Jonas Weber/ });
    expect(row).not.toHaveTextContent("$");
  });

  it("the sidebar's What Atlas did and ⌥⌘I open the page, with no side panel", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    const { user } = await openMainWindow({ engine });
    const rail = () => within(screen.getByRole("navigation", { name: "Atlas" }));

    await railTo(user, "What Atlas did");
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
    expect(screen.queryByRole("complementary", { name: "What Atlas did" })).toBeNull();
    const profile = () => rail().getByRole("button", { name: /account and settings/ });
    expect(profile()).toHaveAttribute("aria-current", "page");
    const icons = (item: HTMLElement) =>
      [...item.querySelectorAll("[data-icon]")].map((icon) => icon.getAttribute("data-icon"));
    const menu = async () => {
      await user.click(profile());
      return within(await screen.findByRole("menu", { name: "Account and settings" }));
    };
    let open = await menu();
    const item = open.getByRole("menuitem", { name: "What Atlas did" });
    expect(item).toHaveAttribute("aria-current", "page");
    expect(icons(item)).toEqual(["layers"]);
    expect(icons(open.getByRole("menuitem", { name: "Connectors" }))).toEqual(["plug"]);
    await user.keyboard("{Escape}");
    await user.click(rail().getByRole("button", { name: "Collapse sidebar" }));
    open = await menu();
    expect(icons(open.getByRole("menuitem", { name: "What Atlas did" }))).toEqual(["layers"]);
    await user.keyboard("{Escape}");
    await user.click(rail().getByRole("button", { name: "Expand sidebar" }));

    await railTo(user, "Connectors");
    await screen.findByRole("heading", { level: 1, name: "Connectors" });
    await user.keyboard("{Meta>}{Alt>}i{/Alt}{/Meta}");
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
    await user.keyboard("{Escape}");
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
  });

  it("shows a send as soon as its card settles, without a reload (live 2026-11-03)", async () => {
    const engine = new FakeEngine();
    engine.trail.records = records();
    await openTrail(engine);
    await within(list()).findByRole("button", { name: /^Emailed Priya Shah/ });

    engine.trail.records = [
      wireRecord({
        id: "card:nina",
        kind: "did",
        at: now() - 60,
        text: "Emailed Nina Park: Prospects",
        origin: "email_draft",
        out: true,
        by: { kind: "spoken", name: null },
      }),
      ...records(),
    ];
    engine.publish("s-acme", "approval.update", {
      card: { ...structuredClone(PRICING_DRAFT), status: "sent" },
    });

    expect(
      await within(list()).findByRole("button", { name: /^Emailed Nina Park: Prospects/ }),
    ).toBeVisible();
  });

  it("counts today's actions across trail pages for Needs you's Done today", async () => {
    const engine = new FakeEngine();
    engine.trail.pageSize = 2;
    const at = Date.now() / 1000;
    engine.trail.records = Array.from({ length: 5 }, (_, index) =>
      wireRecord({
        id: `sent:${index}`,
        kind: "did",
        at: at - index,
        text: `Sent update ${index}`,
        out: true,
        by: { kind: "yes", name: null },
      }),
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    expect(await screen.findByText(/^Done today:/)).toHaveTextContent("Done today: 5");
  });

  it("Routines names the apps routines can read: a connected app Atlas reads, never nothing", async () => {
    const engine = new FakeEngine();
    const google = (product: string, state: SourceHealth["state"]): SourceHealth => ({
      connection_id: "google",
      provider: "google",
      product,
      state,
      reason: "",
    });
    engine.handlers["source.list"] = (_params, { answer }) =>
      answer({
        catalogue: [
          {
            provider: "google",
            transport: "push",
            reason: "",
            products: ["Gmail", "Calendar", "Drive"],
          },
        ],
        connections: [
          google("Gmail", "none"),
          google("Calendar", "monitoring"),
          google("Contacts", "none"),
          google("Drive", "unavailable"),
        ],
      });
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    const reads = await screen.findByRole("region", { name: "What routines can read" });
    expect(await within(reads).findByText("Gmail")).toBeVisible();
    expect(within(reads).getByText("Calendar")).toBeVisible();
    expect(within(reads).queryByText("Contacts")).toBeNull();
    expect(within(reads).queryByText("Drive")).toBeNull();
    expect(within(reads).queryByText("No apps connected yet.")).toBeNull();
    expect(document.querySelector("main .bg-done")).toBeNull();
  });

  it("the doors hold this month's rows the engine's tally counts, read back to the 1st", async () => {
    const engine = new FakeEngine();
    const thisMonth = new Date(new Date().getFullYear(), new Date().getMonth(), 1).getTime() / 1000;
    engine.trail.records = [
      ...records().map((r) => (r.id === "answer:old" ? { ...r, at: now() - 60 } : r)),
      wireRecord({
        id: "answer:last-month",
        kind: "did",
        at: thisMonth - 2 * 24 * HOUR,
        text: "Answered “Who is Leo?”",
        by: { kind: "asked", name: null },
        answer: true,
      }),
    ];
    engine.trail.pageSize = 2;
    engine.money.tally = {
      month: "this",
      figures: [
        { book: "grow", amount_cents: 4_000_000, currency: "USD", basis: "Acme pilot", how: "" },
      ],
      answers: 1,
    };
    const { user } = await openTrail(engine);

    const answers = await screen.findByRole("button", { name: /^\d+ answers?$/ });
    expect(answers).toHaveTextContent("1");
    expect(screen.queryByRole("button", { name: /^Grow/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
    await user.click(answers);
    await waitFor(() =>
      expect(
        within(list())
          .queryAllByRole("button", { name: /^Answered/ })
          .map((b) => b.textContent),
      ).toEqual([expect.stringMatching(/^Answered “Who signs off/)]),
    );
  });

  it("the Answers door lists a researched card the engine counts as an answer", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      wireRecord({
        id: "card:note",
        kind: "did",
        at: now() - 60,
        text: "Added to “Acme call” in Notes",
        by: { kind: "yes", name: null },
        answer: true,
        financial: {
          status: "assessed",
          revision: 1,
          assessed_revision: 1,
          eligible: true,
          category: "answer",
          amount_cents: null,
          currency: null,
          cadence: null,
          outcome_id: "o-note",
          assessment: null,
          error: null,
        },
      }),
    ];
    engine.money.tally = { month: "this", figures: [], answers: 1 };
    const { user } = await openTrail(engine);

    const answers = await screen.findByRole("button", { name: /^\d+ answers?$/ });
    expect(answers).toHaveTextContent("1");
    await user.click(answers);
    await waitFor(() =>
      expect(within(list()).getByRole("button", { name: /^Added to “Acme call”/ })).toBeVisible(),
    );
    expect(screen.queryByText("No answers yet")).toBeNull();
  });

  it("an answer asked on a person's page says so and opens that page, not a chat", async () => {
    const engine = new FakeEngine();
    engine.rolodexPages.fromRows([DANA]);
    engine.trail.records = [
      wireRecord({
        id: "answer:dana",
        kind: "did",
        at: now() - HOUR,
        text: "Answered “What did we agree last time?”",
        detail: "On Dana Kim's page",
        origin: "chat",
        link: { to: "person", id: "people/dana-kim.md", tab: null },
        by: { kind: "asked", name: null },
        answer: true,
        sent: { to: [], subject: null, body: "The **renewal terms** in writing." },
      }),
    ];
    const { user } = await openTrail(engine);

    const row = await within(list()).findByRole("button", {
      name: /^Answered “What did we agree last time\?”/,
    });
    expect(row).toHaveTextContent("On Dana Kim's page");
    expect(row).not.toHaveTextContent("In chat");
    await user.click(row);
    const receipt = screen.getByRole("article", {
      name: "Answered “What did we agree last time?”",
    });
    expect(within(receipt).getByText("renewal terms").tagName).toBe("STRONG");
    expect(receipt).not.toHaveTextContent("**");
    await user.click(within(receipt).getByRole("button", { name: "Open their page" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Dana Kim" })).toBeInTheDocument();
  });

  it("a packaged build with nothing on the Trail says so", async () => {
    await openTrail(new FakeEngine());
    expect(
      await screen.findByText("Atlas hasn't done anything in your name yet."),
    ).toBeInTheDocument();
  });
});
