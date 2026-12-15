// Home's Today's output as one list.
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { eventually } from "./eventually";
import { act, cleanup, screen, within } from "@testing-library/react";
import type { ArtifactView } from "../../src/contract/generated";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { memoryShelf } from "./memory-shelf";
import { openMainWindow, actOf, railTo } from "./open-main-window";
import { engineDoes } from "./open-session";
import {
  RULE,
  minutesAgo,
  DEAL,
  SAVED,
  did,
  report,
  holdUp,
  output,
  titled,
  rowsOf,
  openedUnder,
} from "./home-today-world";

describe("Home's Today's output", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });
  afterEach(() => vi.useRealTimers());

  it("lists what Atlas wrote, found and did together, newest first, its mark saying its kind", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    routineRun(engine, "contoso-run", "Weekly prospects", {
      title: "Contoso is ready to expand to the EU team",
      communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
      scheduled_at: minutesAgo(2),
      worth: { ...DEAL, amount_cents: 1_400_000 },
    });
    engine.trail.records = [
      did({
        id: "card:priya",
        text: "Emailed Priya Shah: Acme pilot, security review notes",
        at: minutesAgo(6),
        by: { kind: "rule", name: RULE },
        value: DEAL,
      }),
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
      }),
      did({
        id: "card:seen",
        text: "Emailed Sam Lee: Follow-up",
        at: minutesAgo(1),
        by: { kind: "auto_review", name: null },
        seen: true,
      }),
    ];
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", { name: /^Emailed Priya Shah/ });
    expect(rowsOf(region).map(titled)).toEqual([
      "Emailed Sam Lee: Follow-up",
      "Contoso is ready to expand to the EU team",
      "Pipeline check, unread",
      "Emailed Priya Shah: Acme pilot, security review notes",
      "Moved Globex renewal to Negotiation in HubSpot",
    ]);
    const [, found, wrote, emailed, moved] = rowsOf(region);
    if (!found || !wrote || !emailed || !moved) throw new Error("Four rows were listed above");
    expect(found).toHaveTextContent(/^Contoso is ready to expand to the EU team/);
    expect(found).not.toHaveTextContent(/Found|Weekly prospects routine/);
    expect(found).toHaveAccessibleDescription(/^Found, Weekly prospects routine/);
    expect(found).toHaveTextContent("Grow $14,000");
    expect(wrote).not.toHaveTextContent(/Wrote/);
    expect(wrote).toHaveAccessibleDescription(/^Wrote, Routine report/);
    expect(wrote).not.toHaveTextContent(/Grow|Save|Answer/);
    expect(emailed).toHaveTextContent(`Allowed by your rule “${RULE}”`);
    expect(emailed).not.toHaveTextContent(/Did ·/);
    expect(emailed).toHaveTextContent("Grow $48,000");
    expect(moved).not.toHaveTextContent(/Auto Review/i);
    expect(moved).not.toHaveAccessibleDescription(/Auto Review/i);
    expect(moved).toHaveAccessibleDescription(/^Did, /);
    expect(moved).not.toHaveTextContent("Answer");
    expect(within(emailed).queryByRole("img", { name: "Done" })).toBeNull();
    expect(within(moved).queryByRole("img", { name: "Done" })).toBeNull();
    expect(within(found).queryByRole("img", { name: "Done" })).toBeNull();
    const seen = within(region).getByRole("button", { name: "Emailed Sam Lee: Follow-up" });
    expect(within(seen).getByText("Emailed Sam Lee: Follow-up")).toHaveClass("font-normal");
  });

  it("leaves out a card that only says how Atlas's own work went: no Finding", async () => {
    const engine = new FakeEngine();
    atlasWork(engine, "move-run", {
      title: "23 Open items closed in the move",
      communication: "Atlas went over every Open item once as they moved and closed 23.",
      scheduled_at: minutesAgo(3),
      status_card: true,
    });
    routineRun(engine, "contoso-run", "Weekly prospects", {
      title: "Contoso is ready to expand to the EU team",
      communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
      scheduled_at: minutesAgo(2),
    });
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", {
      name: actOf("Contoso is ready to expand to the EU team"),
    });
    expect(rowsOf(region).map(titled)).toEqual(["Contoso is ready to expand to the EU team"]);
  });

  it("words a Wrote row as its document's card: a real heading, its line, else where it came from", async () => {
    const said = "Three deals slipped a stage this week; Globex is the largest.";
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4, { preview: said });
    report(engine, "IPL dashboard.html", "Dashboard creation", 6, { kind: "atlas", page: true });
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const pipeline = await within(region).findByRole("button", {
      name: "Pipeline check, unread",
    });
    expect(pipeline).toHaveTextContent(new RegExp(`^Pipeline check${said}`));
    const page = within(region).getByRole("button", { name: "IPL dashboard, unread" });
    expect(page).toHaveTextContent(/^IPL dashboard\d/);
    expect(page).toHaveAccessibleDescription(/^Wrote, Atlas's own work · Dashboard creation/);
    expect(page.querySelector("[data-icon]")).toHaveAttribute("data-icon", "dashboard");
    expect(region).not.toHaveTextContent(/Sources/);
  });

  it("labels morning, pre-meeting, and post-meeting briefs at the right edge, never routine or atlas docs", async () => {
    const engine = new FakeEngine();
    report(engine, "Confirm tester readiness.md", "brief", 10, {
      kind: "morning",
      preview: "First move: check Ohio server.",
    });
    report(engine, "Daily Catch-Up.md", "pre-brief", 8, {
      kind: "pre",
      preview: "You and Akash at 10:30 pm.",
    });
    report(engine, "Investor Sync.md", "post-brief", 6, {
      kind: "post",
      preview: "Share retention numbers by Thursday.",
    });
    report(engine, "IPL dashboard.html", "Dashboard creation", 5, {
      kind: "atlas",
      page: true,
    });
    report(engine, "Pipeline check.md", "Pipeline check", 4, {
      preview: "Three deals slipped.",
    });
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const morning = await within(region).findByRole("button", {
      name: "Confirm tester readiness, unread",
    });
    const pre = within(region).getByRole("button", { name: "Daily Catch-Up, unread" });
    const post = within(region).getByRole("button", { name: "Investor Sync, unread" });
    const atlasDoc = within(region).getByRole("button", { name: "IPL dashboard, unread" });
    const routine = within(region).getByRole("button", { name: "Pipeline check, unread" });

    expect(morning).toHaveTextContent(
      /^Confirm tester readinessFirst move: check Ohio server\.Morning brief/,
    );
    expect(pre).toHaveTextContent(/^Daily Catch-UpYou and Akash at 10:30 pm\.Pre-meeting brief/);
    expect(post).toHaveTextContent(
      /^Investor SyncShare retention numbers by Thursday\.Post-meeting brief/,
    );
    expect(atlasDoc).not.toHaveTextContent(/Pre-meeting brief|Morning brief|Post-meeting brief/);
    expect(routine).not.toHaveTextContent(/Pre-meeting brief|Morning brief|Post-meeting brief/);
  });

  it("keeps the right-aligned Morning brief pill on a read morning brief", async () => {
    const engine = new FakeEngine();
    report(engine, "Confirm tester readiness.md", "brief", 30, {
      kind: "morning",
      preview: "First move: check Ohio server.",
      read: true,
    });
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const morning = await within(region).findByRole("button", {
      name: "Confirm tester readiness",
    });
    expect(morning).toHaveTextContent(
      /^Confirm tester readinessFirst move: check Ohio server\.Morning brief/,
    );
  });

  it("lists nothing a chat made: neither its document nor a result its request let go", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    report(engine, "Treks dashboard.html", "Treks", 5, { kind: "document", page: true });
    engine.trail.records = [
      did({
        id: "card:chat-email",
        text: "Emailed Sam Lee: Lunch",
        at: minutesAgo(3),
        by: { kind: "auto_review", name: null },
        link: { to: "session", id: "chat-1", tab: null },
      }),
    ];
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", { name: /^Pipeline check, / });
    expect(within(region).queryByRole("button", { name: /Treks dashboard/ })).toBeNull();
    expect(within(region).queryByRole("button", { name: /Emailed Sam Lee/ })).toBeNull();
  });

  it("heads the list Today with its count and one All link to What Atlas did, and no sentence", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    engine.trail.records = [
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
      }),
    ];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", { name: /^Moved Globex/ });
    expect(within(region).getByText("2")).toBeVisible();
    expect(region).not.toHaveTextContent(/Nothing here needs you|What Atlas wrote, found and did/);
    expect(within(region).queryByRole("button", { name: "All documents" })).toBeNull();
    await user.click(within(region).getByRole("button", { name: "All" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Activity" })).toBeVisible();
  });

  it("counts what Atlas produced today, seen or not; a seen Result stays, lighter", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    engine.trail.records = [
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
        seen: true,
      }),
    ];
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const region = await output();
    const row = await within(region).findByRole("button", { name: /^Moved Globex/ });
    expect(within(region).getByText("2")).toBeVisible();
    expect(within(row).getByText(/^Moved Globex/)).toHaveClass("font-normal", "text-ink-2");
  });

  it("keeps a door to Documents beside All while there are documents", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const links = within(region).getAllByRole("button", { name: /^(Documents|All)$/ });
    expect(links.map((link) => link.textContent)).toEqual(["Documents", "All"]);
    await user.click(within(region).getByRole("button", { name: "Documents" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Documents" })).toBeVisible();
  });

  it("shows six, then how many more today, which shows the rest in place", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 9 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    expect(rowsOf(region)).toHaveLength(6);
    const drawn = (count: number) => Array.from({ length: count }, (_, index) => `card:${index}`);
    await eventually(() => expect(engine.trail.shown).toEqual(drawn(6)));
    await user.click(within(region).getByRole("button", { name: /^3 more today/ }));
    expect(rowsOf(region).map(titled)).toEqual(
      Array.from({ length: 9 }, (_, index) => `Updated company ${index}`),
    );
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(9)));
  });

  it("draws the folded three until the needs are read, and tells the engine nothing shown till then", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    const list = engine.handlers["approval.list"];
    const late: (() => void)[] = [];
    engine.handlers["approval.list"] = (params, exchange) =>
      list(params, { ...exchange, answer: (answer) => late.push(() => exchange.answer(answer)) });
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() => expect(late.length).toBeGreaterThan(0));
    expect(rowsOf(region)).toHaveLength(3);
    expect(engine.trail.shown).toEqual([]);
    await act(async () => {
      for (const answer of late.splice(0)) answer();
    });
    await eventually(() => expect(rowsOf(region)).toHaveLength(6));
    const drawn = (count: number) => Array.from({ length: count }, (_, index) => `card:${index}`);
    await eventually(() => expect(engine.trail.shown).toEqual(drawn(6)));
  });

  it("folds at three while something holds Atlas up, so its card stays on the first screen", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    holdUp(engine);
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    expect(await screen.findByRole("region", { name: "Needs you" })).toBeVisible();
    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() => expect(rowsOf(region)).toHaveLength(3));
    expect(within(region).getByRole("button", { name: /^4 more today/ })).toBeVisible();
    const drawn = (count: number) => Array.from({ length: count }, (_, index) => `card:${index}`);
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(3)));
    await user.click(within(region).getByRole("button", { name: /^4 more today/ }));
    expect(rowsOf(region)).toHaveLength(7);
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(7)));
  });

  it("folds at one on a window under 640 px while something holds Atlas up, and follows a resize", async () => {
    const window = shortWindow(560);
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    holdUp(engine);
    await openMainWindow({ engine, served: { meetings: "engine" } });
    expect(await screen.findByRole("region", { name: "Needs you" })).toBeVisible();
    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() => expect(rowsOf(region)).toHaveLength(1));
    expect(within(region).getByRole("button", { name: /^6 more today/ })).toBeVisible();
    act(() => window.resize(720));
    await eventually(() => expect(rowsOf(region)).toHaveLength(2));
    expect(within(region).getByRole("button", { name: actOf("Updated company 0") })).toBeVisible();
  });

  it("keeps six on a window under 640 px when nothing holds Atlas up", async () => {
    shortWindow(560);
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() => expect(rowsOf(region)).toHaveLength(6));
  });

  it("folds at one under the open morning brief while something holds Atlas up", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, index) =>
      did({
        id: `card:${index}`,
        text: `Updated company ${index}`,
        origin: "crm",
        at: minutesAgo(index + 1),
        by: { kind: "auto_review", name: null },
      }),
    );
    report(engine, "Your Monday brief.md", "brief", 30, { kind: "morning" });
    holdUp(engine);
    await openMainWindow({ engine, served: { meetings: "engine" } });

    expect(await screen.findByRole("region", { name: "Needs you" })).toBeVisible();
    const region = await output();
    const brief = await within(region).findByRole("button", { description: /^Morning brief/ });
    expect(brief).toHaveAccessibleName(/, unread$/);
    expect(brief).toHaveClass("unread-rest");
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() =>
      expect(
        rowsOf(region).filter((row) =>
          /^Updated company/.test(row.getAttribute("aria-label") ?? ""),
        ),
      ).toHaveLength(1),
    );
    expect(within(region).getByRole("button", { name: /^6 more today/ })).toBeVisible();
    await eventually(() => expect([...new Set(engine.trail.shown)]).toEqual(["card:0"]));
  });

  it("tells the engine only the Results still drawn once documents and Findings have loaded", async () => {
    const engine = new FakeEngine();
    for (let minutes = 1; minutes <= 6; minutes++) {
      report(engine, `Report ${minutes}.md`, `Routine ${minutes}`, minutes);
    }
    engine.trail.records = [
      did({
        id: "card:folded",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(30),
        by: { kind: "auto_review", name: null },
      }),
    ];
    const list = engine.handlers["document.list"];
    let answer: () => void = () => {};
    engine.handlers["document.list"] = (params, exchange) => {
      answer = () => list(params, exchange);
    };
    await openMainWindow({ engine, served: { meetings: "engine" } });
    await eventually(() =>
      expect(engine.requests.map((request) => request.method)).toContain("trail.list"),
    );
    await act(async () => {
      await new Promise((settle) => setTimeout(settle, 50));
    });
    act(() => answer());

    const region = await output();
    await within(region).findByRole("button", { name: /^1 more today/ });
    expect(engine.trail.shown).not.toContain("card:folded");
  });

  it("tells the engine nothing of rows drawn from the page copy until Atlas has answered afresh", async () => {
    const shelf = memoryShelf();
    const withResult = () => {
      const engine = new FakeEngine();
      engine.trail.records = [
        did({
          id: "card:globex",
          text: "Moved Globex renewal to Negotiation in HubSpot",
          origin: "crm",
          at: minutesAgo(8),
          by: { kind: "auto_review", name: null },
        }),
      ];
      return engine;
    };
    await openMainWindow({ engine: withResult(), served: { meetings: "engine" }, pageCopy: shelf });
    await within(await output()).findByRole("button", { name: /^Moved Globex/ });
    await eventually(() =>
      expect([...shelf.reads.values()].map(({ read }) => read.queryKey.join(" "))).toEqual(
        expect.arrayContaining(["trail home unseen-results", "documents"]),
      ),
    );
    cleanup();

    const engine = withResult();
    const list = engine.handlers["document.list"];
    let answer: () => void = () => {};
    engine.handlers["document.list"] = (params, exchange) => {
      answer = () => list(params, exchange);
    };
    await openMainWindow({ engine, served: { meetings: "engine" }, pageCopy: shelf });
    await within(await output()).findByRole("button", { name: /^Moved Globex/ });
    await eventually(() =>
      expect(engine.requests.map((request) => request.method)).toContain("document.list"),
    );
    await engineDoes(() => undefined);
    expect(engine.trail.shown).toEqual([]);

    act(() => answer());
    await eventually(() => expect(engine.trail.shown).toEqual(["card:globex"]));
  });

  it("lists only today's: older Results, Findings and documents stay on What Atlas did and Documents", async () => {
    const yesterday = 24 * 60;
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", yesterday);
    routineRun(engine, "contoso-run", "Weekly prospects", {
      title: "Contoso is ready to expand to the EU team",
      communication: "Ana Silva wrote that Contoso's EU team wants the same plan.",
      scheduled_at: minutesAgo(yesterday),
    });
    engine.trail.records = [
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
      }),
      ...Array.from({ length: 7 }, (_, index) =>
        did({
          id: `card:old-${index}`,
          text: `Updated company ${index}`,
          origin: "crm",
          at: minutesAgo(yesterday + index),
          by: { kind: "auto_review", name: null },
        }),
      ),
    ];
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await within(region).findByRole("button", { name: /^Moved Globex/ });
    expect(rowsOf(region).map(titled)).toEqual(["Moved Globex renewal to Negotiation in HubSpot"]);
    expect(within(region).getByText("1")).toBeVisible();
    expect(within(region).queryByRole("button", { name: / more today/ })).toBeNull();
    expect(engine.trail.shown).not.toContain("card:old-0");
  });

  it("lists every document Atlas made today, read or unread, the unread ones marked", async () => {
    const engine = new FakeEngine();
    report(engine, "Pipeline check.md", "Pipeline check", 4);
    report(engine, "IPL dashboard.html", "Dashboard creation", 6, {
      kind: "atlas",
      read: true,
      page: true,
    });
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const unread = await within(region).findByRole("button", { name: "Pipeline check, unread" });
    const read = within(region).getByRole("button", { name: "IPL dashboard" });
    expect(read).toHaveAccessibleDescription(/Atlas's own work/);
    expect(unread).toHaveTextContent(/^Pipeline check/);
    expect(unread).not.toHaveTextContent(/Unread/);
    expect(read).toHaveTextContent(/^IPL dashboard/);
  });

  it("changes a Did row's tag once its money research finishes, without Home reading again", async () => {
    const engine = new FakeEngine();
    const globex = did({
      id: "card:globex",
      text: "Moved Globex renewal to Negotiation in HubSpot",
      origin: "crm",
      at: minutesAgo(8),
      by: { kind: "auto_review", name: null },
    });
    engine.trail.records = [globex];
    await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const row = await within(region).findByRole("button", { name: /^Moved Globex/ });
    expect(row).not.toHaveTextContent("$");
    await act(async () => {
      engine.trail.records = [{ ...globex, financial: SAVED }];
      for (const socket of engine.sockets)
        socket.deliver({
          jsonrpc: "2.0",
          method: "event",
          params: { type: "financial.changed", payload: { revision: 2 } },
        });
    });
    await eventually(() =>
      expect(within(region).getByRole("button", { name: /^Moved Globex/ })).toHaveTextContent(
        "Save $1,200",
      ),
    );
  });

  it("shows whenever there is a row, with proactivity and briefs off", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      did({
        id: "card:globex",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
      }),
    ];
    await openMainWindow({
      engine,
      served: { meetings: "engine", documents: "empty" },
      sources: { backs: { proactivity: false, briefs: false } },
    });

    const region = await output();
    expect(
      await within(region).findByRole("button", {
        name: actOf("Moved Globex renewal to Negotiation in HubSpot"),
      }),
    ).toBeVisible();
    expect(within(region).getByRole("button", { name: "All" })).toBeVisible();
    expect(within(region).queryByRole("button", { name: "Documents" })).toBeNull();
  });

  it("opens a Finding in place as its row growing, its row naming what it is and its routine", async () => {
    const engine = new FakeEngine();
    routineRun(engine, "wingtip-run", "Hiring signals", {
      title: "Wingtip is hiring 40 sales reps",
      communication: "Wingtip's careers page lists 40 sales roles.",
      scheduled_at: minutesAgo(2),
    });
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    const row = await within(region).findByRole("button", {
      name: actOf("Wingtip is hiring 40 sales reps"), // allow-word: rep
    });
    expect(row).toHaveAttribute("aria-expanded", "false");
    await user.click(row);
    const body = await openedUnder(row);
    // What it is and where it came from, said once, on its row
    // (docs/adr/2026-11-06-cards-say-each-thing-once.md): the body under it is no second card.
    expect(row).toHaveAccessibleDescription(/^Found, Hiring signals routine/);
    expect(row).not.toHaveTextContent(/Found/);
    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(body).toHaveTextContent("Wingtip's careers page lists 40 sales roles.");
    expect(body).not.toHaveTextContent("Wingtip is hiring 40 sales reps"); // allow-word: rep
    expect(body).not.toHaveTextContent("Found");
    expect(body.querySelector("[data-card]")).toBeNull();
    for (const key of ["Dismiss", "Ask Atlas"])
      expect(within(body).getByRole("button", { name: key })).toBeVisible();
    expect(within(body).getByRole("button", { name: "More" })).toBeVisible();
    const surface = row.closest("li");
    expect([...document.querySelectorAll(".dotlight")]).toEqual([surface]);
    expect(surface?.querySelector("[data-open-surface]")).toHaveClass("raise");
    expect(surface).toHaveAttribute("aria-current", "true");
    expect(surface?.querySelectorAll("[data-card]")).toHaveLength(0);
    await user.keyboard("{Escape}");
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(row).toHaveFocus();
    expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(row.closest("li")?.querySelector("[data-open-surface]")).toBeNull();
  });

  it.each([
    ["past the window's foot, comes into view with 20 px under it", 700, 220],
    ["in view but under 20 px from the foot, comes up to 20 px clear", 495, 15],
    ["already in view with room, leaves the page still", 400, null],
  ] as const)("a Finding opened low on the page, %s", async (_, bottom, target) => {
    const engine = new FakeEngine();
    routineRun(engine, "wingtip-run", "Hiring signals", {
      title: "Wingtip is hiring 40 sales reps", // allow-word: rep
      communication: "Wingtip's careers page lists 40 sales roles.",
      scheduled_at: minutesAgo(2),
    });
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
    const region = await output();
    const row = await within(region).findByRole("button", {
      name: actOf("Wingtip is hiring 40 sales reps"), // allow-word: rep
    });
    const box = (top: number, end: number) => ({ top, bottom: end }) as DOMRect;
    const measured = vi
      .spyOn(Element.prototype, "getBoundingClientRect")
      .mockImplementation(function (this: Element) {
        if (this.tagName === "MAIN") return box(0, 500);
        if (this.matches("[data-card]")) return box(bottom - 120, bottom);
        return box(0, 0);
      });
    const scrolled = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollTo", {
      // This page's moves only: an earlier test's page, gone, may still be ending a smooth one.
      value(this: HTMLElement, to: ScrollToOptions) {
        if (this.isConnected) scrolled(to);
      },
      configurable: true,
      writable: true,
    });
    onTestFinished(() => {
      delete (HTMLElement.prototype as { scrollTo?: unknown }).scrollTo;
    });
    await user.click(row);
    await openedUnder(row);
    if (target === null) {
      await new Promise((resolve) => setTimeout(resolve, 100));
      expect(scrolled).not.toHaveBeenCalled();
    } else
      await eventually(() =>
        expect(scrolled).toHaveBeenCalledWith(expect.objectContaining({ top: target })),
      );
    measured.mockRestore();
  });
  it("opens a Finding's Canvas in Make from both its file row and its Open in Make footer button", async () => {
    const engine = new FakeEngine();
    const canvas: ArtifactView = {
      id: "canvas-home-v1",
      task_id: "canvas-run",
      session_id: "job-canvas-run",
      reply_id: null,
      name: "Q4 pipeline.canvas.tsx",
      kind: "canvas",
      media_type: "text/plain",
      size: 900,
      digest: "digest-home",
      created_at: Date.now() / 1000,
      version_of: "canvas-q4",
    };
    engine.publishedFiles.set(canvas.id, canvas);
    engine.canvases = [
      {
        canvas_id: "canvas-q4",
        title: "Q4 pipeline",
        version: 1,
        module: 'export default function C() { return "ok"; }',
        file_id: canvas.id,
        updated_at: canvas.created_at,
        live_consent: "none",
      },
    ];
    routineRun(engine, "canvas-run", "Weekly board", {
      title: "Pipeline board updated",
      communication: "Updated the live Q4 Canvas.",
      scheduled_at: minutesAgo(2),
      files: [canvas],
    });
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await user.click(
      await within(region).findByRole("button", { name: actOf("Pipeline board updated") }),
    );
    const openMakeBtn = await within(region).findByRole("button", { name: "Open in Make" });
    await user.click(openMakeBtn);

    await screen.findByRole("heading", { level: 1, name: "Q4 pipeline" });
    expect(document.querySelector('[data-piece-open="of:canvas-q4"]')).not.toBeNull();

    await railTo(user, "Home");
    const homeRegion = await output();
    await user.click(
      await within(homeRegion).findByRole("button", { name: actOf("Pipeline board updated") }),
    );
    const fileCard = await within(homeRegion).findByRole("group", {
      name: "Q4 pipeline.canvas.tsx",
    });
    await user.click(within(fileCard).getByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { level: 1, name: "Q4 pipeline" });
    expect(document.querySelector('[data-piece-open="of:canvas-q4"]')).not.toBeNull();
  });
});

describe("Home for a returning user", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });
  afterEach(() => vi.useRealTimers());

  const twoDaysAgo = (n: number) =>
    did({
      id: `card:old-${n}`,
      text: `Updated company ${n}`,
      origin: "crm",
      at: minutesAgo(2 * 24 * 60 + n),
      by: { kind: "auto_review", name: null },
    });

  it("with nothing today and three unseen acts, leads with Since you were last here and those three", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [twoDaysAgo(1), twoDaysAgo(2), twoDaysAgo(3)];
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const since = await screen.findByRole("region", { name: "Since you were last here" });
    await within(since).findByRole("button", { name: actOf("Updated company 1") });
    expect(rowsOf(since).map(titled)).toEqual([
      "Updated company 1",
      "Updated company 2",
      "Updated company 3",
    ]);
    expect(screen.queryByRole("region", { name: "Updates" })).toBeNull();
    await user.click(within(since).getByRole("button", { name: "All" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Activity" })).toBeVisible();
  });

  it("shows five at most", async () => {
    const engine = new FakeEngine();
    engine.trail.records = Array.from({ length: 7 }, (_, n) => twoDaysAgo(n));
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const since = await screen.findByRole("region", { name: "Since you were last here" });
    await within(since).findByRole("button", { name: actOf("Updated company 0") });
    expect(rowsOf(since)).toHaveLength(5);
  });

  it("with one act today, it is Today again, holding only today's", async () => {
    const engine = new FakeEngine();
    engine.trail.records = [
      did({
        id: "card:today",
        text: "Moved Globex renewal to Negotiation in HubSpot",
        origin: "crm",
        at: minutesAgo(8),
        by: { kind: "auto_review", name: null },
      }),
      twoDaysAgo(1),
    ];
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const region = await output();
    await within(region).findByRole("button", { name: /^Moved Globex/ });
    expect(rowsOf(region)).toHaveLength(1);
    expect(screen.queryByRole("region", { name: "Since you were last here" })).toBeNull();
  });

  it("with nothing today and nothing unseen, draws neither", async () => {
    const engine = new FakeEngine();
    await openMainWindow({ engine, served: { meetings: "engine" } });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("region", { name: "Since you were last here" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Updates" })).toBeNull();
  });
});

afterEach(() => vi.unstubAllGlobals());

function shortWindow(height: number) {
  const listeners = new Set<() => void>();
  const state = { height };
  vi.stubGlobal("matchMedia", (query: string) => {
    const max = /max-height: (\d+)px/.exec(query);
    return {
      get matches() {
        return max ? state.height <= Number(max[1]) : false;
      },
      addEventListener: (_: string, run: () => void) => listeners.add(run),
      removeEventListener: (_: string, run: () => void) => listeners.delete(run),
      addListener: (run: () => void) => listeners.add(run),
      removeListener: (run: () => void) => listeners.delete(run),
    };
  });
  return {
    resize(to: number) {
      state.height = to;
      for (const run of listeners) run();
    },
  };
}
