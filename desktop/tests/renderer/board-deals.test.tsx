// Sales' Deals (spec story 20): each open deal once, as a table of the deal (its company and the
// person on it last in touch), its stage, its value in its own currency and its last touch, the
// deals gone quiet first.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { type BoardReads, boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { dealsOf } from "../../src/renderer/app/work/board/board-data";
import { fmtAmount } from "../../src/renderer/app/rolodex";
import { draw, emptyReads, NOW, openDeal, page, shelvesDrawn } from "./board-fixtures";

/** 2026-11-13: quiet since 2026-10-20 is 24 days, past the Rolodex's twelve. */
const ROLLOUT = openDeal(52_000, {
  name: "Rollout",
  stage: "negotiating",
  close: "2026-12-20",
  last_touch: "2026-11-10",
});
const TRIAL = openDeal(8_000, {
  name: "Trial",
  currency: "EUR",
  stage: "replied",
  last_touch: "2026-10-20",
});
const RENEWAL = openDeal(30_000, { name: "Renewal", stage: "contacted" });

const PAGES = [
  page("people/ana-ruiz.md", {
    company: "companies/fieldline.md",
    company_name: "Fieldline",
    last_touch: "2026-11-01",
    open_deal: ROLLOUT,
  }),
  page("people/ben-ode.md", {
    company: "companies/fieldline.md",
    company_name: "Fieldline",
    last_touch: "2026-11-10",
    open_deal: ROLLOUT,
  }),
  page("people/dan-keel.md", {
    company: "companies/keel.md",
    company_name: "Keel",
    tab: "clients",
    last_touch: "2026-10-20",
    open_deal: TRIAL,
  }),
  page("people/cara-lin.md", {
    company: "companies/wingtip.md",
    company_name: "Wingtip",
    last_touch: null,
    open_deal: RENEWAL,
  }),
  page("people/sam-lee.md", { tab: "vendors", open_deal: openDeal(99_000) }),
  page("people/no-deal.md", { waiting_on_user: true }),
];

function drawSales(reads: BoardReads) {
  return draw(
    <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
  );
}

describe("Sales' deals", () => {
  it("are each prospect's or client's open deal once, quiet first, then the larger", () => {
    const rows = dealsOf(PAGES, NOW, undefined);
    expect(rows.map((row) => [row.deal.name, row.entry.name, row.quiet])).toEqual([
      ["Trial", "Dan Keel", 24],
      ["Rollout", "Ben Ode", null],
      ["Renewal", "Cara Lin", null],
    ]);
  });

  it("draw as a table: the deal, its stage, its value in its own currency and its last touch", () => {
    const { container } = drawSales(emptyReads("sales", { pages: PAGES }));
    expect(shelvesDrawn(container)).toContain("deals");
    const shelf = container.querySelector<HTMLElement>("[data-shelf='deals']");
    if (!shelf) throw new Error("no Deals");
    const table = within(shelf);
    for (const head of ["Deal", "Stage", "Value", "Last touch"])
      expect(table.getByText(head)).toBeInTheDocument();

    const rollout = table.getByRole("button", { name: "Fieldline, Ben Ode" });
    expect(rollout).toHaveTextContent("Negotiating");
    expect(rollout).toHaveTextContent("Closes Dec 20");
    expect(rollout).toHaveTextContent(fmtAmount(52_000, "USD"));
    expect(rollout).toHaveTextContent("Nov 10");
    expect(rollout).not.toHaveTextContent("Gone quiet");

    const trial = table.getByRole("button", { name: "Keel, Dan Keel" });
    expect(trial).toHaveTextContent("Gone quiet");
    expect(trial).toHaveTextContent("Replied");
    expect(trial).toHaveTextContent(fmtAmount(8_000, "EUR"));
    expect(trial).toHaveTextContent("24 days ago");

    const rows = table.getAllByRole("button").filter((b) => b.hasAttribute("data-roving"));
    expect(rows.map((row) => row.getAttribute("aria-label"))).toEqual([
      "Keel, Dan Keel",
      "Fieldline, Ben Ode",
      "Wingtip, Cara Lin",
    ]);
    expect(shelf.textContent).not.toContain(fmtAmount(60_000, "USD"));
  });

  it("count quiet days on the user's calendar, as Atlas noticed counts them", () => {
    const morning = Date.UTC(2026, 10, 13, 9, 0);
    drawSales(emptyReads("sales", { pages: PAGES, now: morning }));
    expect(screen.getByRole("button", { name: "Keel, Dan Keel" })).toHaveTextContent("24 days ago");
  });

  it("count quiet days in the user's own time zone, not this computer's", () => {
    // 3 pm UTC on Nov 13 on this computer's clock is already Nov 14 in Auckland.
    drawSales(emptyReads("sales", { pages: PAGES, zone: "Pacific/Auckland" }));
    expect(screen.getByRole("button", { name: "Keel, Dan Keel" })).toHaveTextContent("25 days ago");
  });

  it("say a last touch and a close date on the user's own calendar, not this computer's", () => {
    // Nov 13 3 pm UTC on this computer's clock is Nov 14 in Auckland: Nov 12 is two days back
    // there, and Nov 13 is past.
    const harbor = page("people/cara-lin.md", {
      company: "companies/harbor.md",
      company_name: "Harbor",
      last_touch: "2026-11-12",
      open_deal: openDeal(30_000, {
        name: "Renewal",
        close: "2026-11-13",
        last_touch: "2026-11-12",
      }),
    });
    drawSales(emptyReads("sales", { pages: [harbor], zone: "Pacific/Auckland" }));
    const row = screen.getByRole("button", { name: "Harbor, Cara Lin" });
    expect(row).toHaveTextContent("Nov 12");
    expect(row).not.toHaveTextContent("Yesterday");
    expect(row).toHaveTextContent("Was due to close yesterday");
  });

  it("say no close date and Never for a deal with neither", () => {
    const { container } = drawSales(emptyReads("sales", { pages: PAGES }));
    const renewal = screen.getByRole("button", { name: "Wingtip, Cara Lin" });
    expect(renewal).toHaveTextContent("Contacted");
    expect(renewal).not.toHaveTextContent("Closes");
    expect(renewal).toHaveTextContent("Never");
    expect(container.innerHTML).not.toMatch(/text-grow|bg-grow|text-save|bg-save/);
  });

  it("open the person's page", async () => {
    const user = userEvent.setup();
    const { navigator } = drawSales(emptyReads("sales", { pages: PAGES }));
    await user.click(screen.getByRole("button", { name: "Fieldline, Ben Ode" }));
    expect(navigator.$nav.get()).toMatchObject({ id: "people/ben-ode.md" });
  });

  it("are not drawn when no row carries an open deal", () => {
    const pages = PAGES.map((p) => ({ ...p, open_deal: null }));
    const { container } = drawSales(emptyReads("sales", { pages }));
    expect(shelvesDrawn(container)).not.toContain("deals");
    expect(dealsOf(pages, NOW, undefined)).toEqual([]);
  });
});
