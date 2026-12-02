// Home's Today's output as one list (.scratch/home-today-output/issues/01): what Atlas wrote (a
// document made today, read or unread), found (a Finding) and did (a Result, work that went with no
// card the user has not seen yet) today, newest first, its mark saying its kind (no kind word), Found and Did
// ending in their Grow or Save figure, which changes once a Result's money research finishes, six
// shown (three while Home shows a holding-up card, one under the unread brief row as well) and the
// rest one press away, whether or not this Atlas writes documents.
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { eventually } from "./eventually";
import { act, screen, within } from "@testing-library/react";
import { atlasWork, routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, actOf } from "./open-main-window";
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
      // Seen already: still today's, told by its weight (R104).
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
    // The mark says the kind (REDESIGN-R5 P4): no kind word, and a line that only names where
    // it came from is left to the row's description.
    expect(found).toHaveTextContent(/^Contoso is ready to expand to the EU team/);
    expect(found).not.toHaveTextContent(/Found|Weekly prospects routine/);
    expect(found).toHaveAccessibleDescription(/^Found, Weekly prospects routine/);
    expect(found).toHaveTextContent("Grow $14,000");
    expect(wrote).not.toHaveTextContent(/Wrote/);
    expect(wrote).toHaveAccessibleDescription(/^Wrote, Routine report/);
    // A document carries no tag.
    expect(wrote).not.toHaveTextContent(/Grow|Save|Answer/);
    expect(emailed).toHaveTextContent(`Allowed by your rule “${RULE}”`);
    expect(emailed).not.toHaveTextContent(/Did ·/);
    expect(emailed).toHaveTextContent("Grow $48,000");
    // A Result with no money view ends in nothing: the Answer tag is the open card's (N2).
    expect(moved).toHaveTextContent("Allowed by Auto Review");
    expect(moved).not.toHaveTextContent("Answer");
    // What Atlas did is done: its mark says so; what it found or wrote isn't an action.
    expect(within(emailed).getByRole("img", { name: "Done" })).toBeInTheDocument();
    expect(within(moved).getByRole("img", { name: "Done" })).toBeInTheDocument();
    expect(within(found).queryByRole("img", { name: "Done" })).toBeNull();
    // Seen, it stays, its title in the lighter weight (R104).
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
    // Live 2026-11-07 the Open-items move's card sat in Today's output as Found.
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
    // R136: its printed title, then its state; what it is goes in its description.
    const page = within(region).getByRole("button", { name: "IPL dashboard, unread" });
    // Only where it came from: a one-line row, the source in its description.
    expect(page).toHaveTextContent(/^IPL dashboard\d/);
    expect(page).toHaveAccessibleDescription(/^Wrote, Atlas's own work · Dashboard creation/);
    expect(page.querySelector("[data-icon]")).toHaveAttribute("data-icon", "dashboard");
    expect(region).not.toHaveTextContent(/Sources/);
  });

  // The user, 2026-11-06: chat is the reactive part; what it made stays in the chat (and on
  // Documents), never on Home, which is Atlas's own work's and the user's routines'.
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
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
  });

  it("R104: counts what Atlas produced today, seen or not; a seen Result stays, lighter", async () => {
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

  it("keeps a door to Documents beside All while there are documents (R45)", async () => {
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
    // Only the Results drawn get their money research: the six, not the three folded away.
    const drawn = (count: number) => Array.from({ length: count }, (_, index) => `card:${index}`);
    await eventually(() => expect(engine.trail.shown).toEqual(drawn(6)));
    await user.click(within(region).getByRole("button", { name: /^3 more today/ }));
    expect(rowsOf(region).map(titled)).toEqual(
      Array.from({ length: 9 }, (_, index) => `Updated company ${index}`),
    );
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(9)));
  });

  it("draws the folded three until the needs are read, and tells the engine nothing shown till then (R21)", async () => {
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
    // The approval list answers late: Home cannot yet know whether something stops Atlas.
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
    // Once read with nothing in Now: six, and only those six are told.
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

    expect(await screen.findByRole("region", { name: "Stopping Atlas" })).toBeVisible();
    const region = await output();
    await within(region).findByRole("button", { name: actOf("Updated company 0") });
    await eventually(() => expect(rowsOf(region)).toHaveLength(3));
    expect(within(region).getByRole("button", { name: /^4 more today/ })).toBeVisible();
    // Only the three drawn get their money research until the rest open.
    const drawn = (count: number) => Array.from({ length: count }, (_, index) => `card:${index}`);
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(3)));
    await user.click(within(region).getByRole("button", { name: /^4 more today/ }));
    expect(rowsOf(region)).toHaveLength(7);
    await eventually(() => expect([...new Set(engine.trail.shown)].sort()).toEqual(drawn(7)));
  });

  // R85: under 640 px tall, while something stops Atlas, Today folds to one row so the Stopping
  // Atlas label reaches the first screen; a resize only changes how many rows show.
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
    expect(await screen.findByRole("region", { name: "Stopping Atlas" })).toBeVisible();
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

    expect(await screen.findByRole("region", { name: "Stopping Atlas" })).toBeVisible();
    const region = await output();
    // The unread brief is the list's first row on the resting card (REDESIGN-R5 01; R134: the
    // raise is the keyboard's place), not a card.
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
    // The documents answer late, after the Results: until then the Result looks like a top six row.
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
    // R136: an unread row is named `<printed title>, unread`; a read one by its title alone, with
    // no Unread prefix anywhere.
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
    // No documents: no door to an empty page (R45).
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
    // What it is and where it came from, said once, on its row (GLOSSARY: Top line, 2026-11-07;
    // docs/adr/2026-11-06-cards-say-each-thing-once.md): the body under it is no second card.
    expect(row).toHaveAccessibleDescription(/^Found, Hiring signals routine/);
    expect(row).not.toHaveTextContent(/Found/);
    expect(row).toHaveAttribute("aria-expanded", "true");
    expect(body).toHaveTextContent("Wingtip's careers page lists 40 sales roles.");
    expect(body).not.toHaveTextContent("Wingtip is hiring 40 sales reps"); // allow-word: rep
    expect(body).not.toHaveTextContent("Found");
    expect(body.querySelector("[data-card]")).toBeNull();
    // Three word keys (R86). A routine the user made is their own work: no Stop bringing these,
    // so no More.
    for (const key of ["Not now", "Dismiss", "Ask Atlas"])
      expect(within(body).getByRole("button", { name: key })).toBeVisible();
    expect(within(body).queryByRole("button", { name: "More" })).toBeNull();
    // R46: the row and its body are one raised surface, the lit card: the only light on the page.
    const surface = row.closest("li");
    expect([...document.querySelectorAll(".dotlight")]).toEqual([surface]);
    // The raise is its own layer over the light, under the row and its body.
    expect(surface?.querySelector("[data-open-surface]")).toHaveClass("raise");
    expect(surface).toHaveAttribute("aria-current", "true");
    expect(surface?.querySelectorAll("[data-card]")).toHaveLength(0);
    // Escape closes it back to its row, focus on the row, and leaves no light.
    await user.keyboard("{Escape}");
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(row).toHaveFocus();
    expect(document.querySelectorAll(".dotlight")).toHaveLength(0);
    expect(row.closest("li")?.querySelector("[data-open-surface]")).toBeNull();
  });

  it.each([
    // R121 (c): 20 px clear under its light where the window holds it with that room.
    ["past the window's foot, comes into view with 20 px under it", 700, 220],
    ["in view but under 20 px from the foot, comes up to 20 px clear", 495, 15],
    ["already in view with room, leaves the page still", 400, null],
  ] as const)("a Finding opened low on the page, %s (R20, R96)", async (_, bottom, target) => {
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
      value: scrolled,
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
});

// D-3 (Akash 2026-11-10; FIX-SPEC-R5 R32): a returning user whose today is empty is met by what
// Atlas did that they have not seen, under "Since you were last here", from the unseen Results
// Home already reads (no new read).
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
    expect(screen.queryByRole("region", { name: "Today" })).toBeNull();
    await user.click(within(since).getByRole("button", { name: "All" }));
    expect(await screen.findByRole("heading", { level: 1, name: "What Atlas did" })).toBeVisible();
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
    expect(screen.queryByRole("region", { name: "Today" })).toBeNull();
  });
});

afterEach(() => vi.unstubAllGlobals());

/** A window `height` px tall, as `matchMedia` answers for it; `resize` re-answers its listeners. */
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
