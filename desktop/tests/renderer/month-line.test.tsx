// Home and Trail use canonical money; the legacy tally supplies only answer counts.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { FinancialEntry, MonthFigure, RoutineView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, searchTo } from "./open-main-window";

const figure = (book: "grow" | "save", dollars: number, currency = "USD"): MonthFigure => ({
  book,
  amount_cents: dollars * 100,
  currency,
  basis: book === "grow" ? "Acme pilot" : "Globex renewal",
  how: "Acme pilot $40,000, from 1 draft that went out; each deal counted once, at its latest amount",
});

function routine(id: string, name: string, worth: MonthFigure[], builtIn = false): RoutineView {
  return {
    id,
    name,
    instruction: `${name} instruction`,
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: null,
    built_in: builtIn,
    runs: [],
    skipped: [],
    worth,
  };
}

describe("Home's line of money", () => {
  it("in a development build reads the engine's money too, never the sample's", async () => {
    const engine = new FakeEngine();
    engine.money.financial = { month: "2026-10", in_play: [figure("grow", 5_000)], realized: [] };
    // The window as `bun run dev` opens it, with the samples where it reads them.
    await openMainWindow({ engine, build: "dev" });

    expect(await screen.findByRole("group", { name: "In play · Grow $5,000" })).toBeVisible();
    expect(screen.queryByText(/31,200/)).toBeNull();
  });

  it("says what was realized this month once anything was, and Trail keeps the answer count", async () => {
    const engine = new FakeEngine();
    engine.money.tally = { month: "2026-10", figures: [figure("grow", 999_999)], answers: 14 };
    engine.money.financial = {
      month: "2026-10",
      in_play: [figure("grow", 31_200), figure("save", 22_500), figure("grow", 12_000, "EUR")],
      realized: [figure("save", 500)],
    };
    const { user } = await openMainWindow({ engine });

    // Something was realized this month, so the line says that; a book with nothing is left out.
    expect(
      await screen.findByRole("group", { name: "Realized this month · Save $500 · 14 answers" }),
    ).toBeVisible();
    expect(screen.queryByText(/^In play/)).toBeNull();
    expect(screen.queryByText(/999,999/)).toBeNull();
    expect(engine.requests.filter((r) => r.method === "financial.summary")).toEqual([
      expect.objectContaining({ params: {} }),
    ]);

    // Its figure is the key to what makes it up (REDESIGN-R5 01: no "What makes it up" link).
    expect(screen.queryByRole("button", { name: "What makes it up" })).toBeNull();
    await user.click(screen.getByRole("button", { name: /Save \$500/ }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "What Atlas did" }),
    ).toBeInTheDocument();
    // The doors say what Home's line says: what was realized this month.
    const doors = screen.getByRole("group", { name: "This month's doors" });
    // A money door with nothing in it isn't shown (issue 76): no Grow $0 box.
    expect(within(doors).queryByRole("button", { name: /^Grow/ })).toBeNull();
    expect(within(doors).getByRole("button", { name: /^Save/ })).toHaveTextContent("$500");
    expect(within(doors).getByRole("button", { name: /^\d+ answers?$/ })).toHaveTextContent("14");
  });

  it("keeps a book with only euros separate from dollars", async () => {
    const engine = new FakeEngine();
    engine.money.tally = { month: "2026-10", figures: [], answers: 1 };
    engine.money.financial = {
      month: "2026-10",
      in_play: [figure("save", 9_000, "EUR")],
      realized: [],
    };
    await openMainWindow({ engine });

    expect(
      await screen.findByRole("group", { name: "In play · Save €9,000 · 1 answer" }),
    ).toBeVisible();
  });

  it("with answers but no money yet, draws no money line (answers are not drawn on Home)", async () => {
    const engine = new FakeEngine();
    engine.money.tally = { month: "2026-10", figures: [], answers: 7 };
    await openMainWindow({ engine });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("group", { name: /answers/ })).toBeNull();
    expect(screen.queryByText(/7 answers/)).toBeNull();
  });

  it("says nothing on Home when nothing is in play or realized, and no empty Trail doors", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText(/^(In play|Realized this month)/)).toBeNull();
    await searchTo(user, "What Atlas did");
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
    expect(screen.queryByRole("group", { name: "This month's doors" })).toBeNull();
  });
});

/** One benefit behind the totals, as the engine's breakdown lists it. */
function benefit(
  id: string,
  goal: string,
  book: "grow" | "save",
  inPlay: number,
  realized: number,
): FinancialEntry {
  return {
    id,
    category: book,
    currency: "USD",
    amount_cents: (inPlay + realized) * 100,
    aggregate_cents: (inPlay + realized) * 100,
    remaining_cents: inPlay * 100,
    realized_cents: realized * 100,
    card_keys: [`card-${id}`],
    explanation: {
      reason: `${goal} adds income.`,
      goal,
      success_condition: "The order is signed.",
      sources: [`${goal} in HubSpot`],
      assumptions: [],
      uncertainty: "",
      calculation: `${goal}: $${(inPlay + realized).toLocaleString("en-US")}`,
      relevance: "",
    },
  };
}

describe("What makes it up", () => {
  const BENEFITS = [
    benefit("acme", "Acme pilot", "grow", 10_000, 5_000),
    benefit("globex", "Globex expansion", "grow", 21_200, 0),
  ];

  it("its doors say what Home's line says, and a door lists the benefits realized this month", async () => {
    const engine = new FakeEngine();
    engine.money.tally = { month: "2026-10", figures: [], answers: 3 };
    engine.money.financial = {
      month: "2026-10",
      in_play: [figure("grow", 31_200)],
      realized: [figure("grow", 5_000)],
      outcomes: BENEFITS,
    };
    const { user } = await openMainWindow({ engine });
    const line = await screen.findByRole("group", {
      name: "Realized this month · Grow $5,000 · 3 answers",
    });
    // The month line: each book's coloured mark (its word heard) and the figure in bold.
    expect(line).toHaveTextContent("Grow: Grow $5,000");
    expect(within(line).getByText("$5,000").tagName).toBe("B");
    expect(line).not.toHaveTextContent("3 answers");
    await user.click(within(line).getByRole("button", { name: /Grow \$5,000/ }));
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });

    // One summary only: the doors, said as Home says it.
    expect(screen.queryByRole("region", { name: "Financial benefits" })).toBeNull();
    // The doors are the money line itself: no caption telling the user to press one.
    expect(screen.queryByText(/press one to see what makes it up/)).toBeNull();
    const doors = screen.getByRole("group", { name: "This month's doors" });
    expect(within(doors).getByRole("button", { name: /^Grow/ })).toHaveTextContent("$5,000");
    expect(within(doors).getByRole("button", { name: /^\d+ answers?$/ })).toHaveTextContent("3");

    // The figure opened its book's breakdown: the Grow door is pressed already.
    expect(within(doors).getByRole("button", { name: /^Grow/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const behind = screen.getByRole("region", { name: "What makes up Grow" });
    expect(behind).toHaveTextContent("$5,000Grow· Acme pilot");
    expect(behind).not.toHaveTextContent("Globex expansion");
  });

  it("with nothing realized, its doors are what is in play, and a door's benefits add up to it", async () => {
    const engine = new FakeEngine();
    engine.money.financial = {
      month: "2026-10",
      in_play: [figure("grow", 31_200)],
      realized: [],
      outcomes: BENEFITS.map((b) => ({ ...b, realized_cents: 0 })),
    };
    const { user } = await openMainWindow({ engine });
    await user.click(await screen.findByRole("button", { name: /Grow \$31,200/ }));
    await screen.findByRole("heading", { level: 1, name: "What Atlas did" });
    expect(screen.queryByText(/press one to see what makes it up/)).toBeNull();
    const doors = screen.getByRole("group", { name: "This month's doors" });
    expect(within(doors).getByRole("button", { name: /^Grow/ })).toHaveTextContent("$31,200");

    // The figure opened its book's breakdown: the Grow door is pressed already.
    expect(within(doors).getByRole("button", { name: /^Grow/ })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    const behind = screen.getByRole("region", { name: "What makes up Grow" });
    expect(behind).toHaveTextContent("$10,000Grow· Acme pilot");
    expect(behind).toHaveTextContent("$21,200Grow· Globex expansion");
  });
});

describe("routines' worth", () => {
  it("shows each routine's figures on its card and the engine's total, each deal once", async () => {
    const engine = new FakeEngine();
    engine.routines.set(
      "follow-ups",
      routine("follow-ups", "Pilot follow-ups", [figure("grow", 40_000)]),
    );
    engine.routines.set(
      "renewals",
      routine("renewals", "Renewal nudges", [figure("save", 6_400), figure("grow", 12_000, "EUR")]),
    );
    engine.routines.set("quiet", routine("quiet", "Pipeline recap", []));
    // A second routine's card for the same Acme pilot: the engine counts the deal once.
    engine.routines.set("nudges", routine("nudges", "Pilot nudges", [figure("grow", 40_000)]));
    engine.work.routinesWorth = [
      figure("grow", 40_000),
      figure("save", 6_400),
      figure("grow", 12_000, "EUR"),
    ];
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");

    expect(
      await screen.findByText(
        (_, node) =>
          node?.tagName === "P" &&
          // R49: each figure with its book's dot, one per book and currency; R90: three or more read as a list.
          node.textContent ===
            "4 of your routines running · this month they put Grow: $40,000, Save: $6,400, and Grow: €12,000 in play",
      ),
    ).toBeInTheDocument();
    // Each routine is a row saying what it put in play this month.
    const yours = screen.getByRole("region", { name: "Your routines" });
    const row = (name: string) =>
      within(yours).getByRole("button", { name }).closest("li") as HTMLElement;
    const pilot = row("Pilot follow-ups");
    expect(pilot).toHaveTextContent("$40,000");
    // The figure names its deal on hover.
    expect(within(pilot).getByTitle("Acme pilot")).toHaveTextContent("$40,000");
    const renewals = row("Renewal nudges");
    expect(renewals).toHaveTextContent("$6,400");
    expect(renewals).toHaveTextContent("€12,000");
    expect(row("Pipeline recap")).not.toHaveTextContent("$");
  });

  it("opens a routine's figure with how it adds up", async () => {
    const engine = new FakeEngine();
    engine.routines.set(
      "follow-ups",
      routine("follow-ups", "Pilot follow-ups", [figure("grow", 40_000)]),
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, "Routines");
    await user.click(await screen.findByRole("button", { name: "Pilot follow-ups" }));

    const sheet = await screen.findByRole("dialog", { name: "Pilot follow-ups" });
    await user.click(within(sheet).getByRole("button", { name: "How?" }));
    expect(sheet).toHaveTextContent(
      "Acme pilot $40,000, from 1 draft that went out; each deal counted once, at its latest amount",
    );
  });
});
