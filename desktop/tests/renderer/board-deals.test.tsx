// Sales' Deals: each open deal once, a card in its stage's column with its company, the person on
// it last in touch, its value in its own currency and when it closes or how long it has been quiet;
// moved to another stage by its menu or by hand, Atlas is asked to move it.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ToastHost } from "../../src/renderer/components/toast";
import { type BoardReads, boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { dealsOf } from "../../src/renderer/app/work/board/board-data";
import { stagesOf, worthOf } from "../../src/renderer/app/work/board/DealsBoard";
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

/** A column's name and the deals in it. */
const columnOf = (column: HTMLElement) => [
  column.getAttribute("aria-label")?.split(",")[0],
  [...column.querySelectorAll("[data-deal]")].map((deal) => deal.getAttribute("aria-label")),
];

describe("Sales' deals", () => {
  it("are each prospect's or client's open deal once, quiet first, then the larger", () => {
    const rows = dealsOf(PAGES, NOW, undefined);
    expect(rows.map((row) => [row.deal.name, row.entry.name, row.quiet])).toEqual([
      ["Trial", "Dan Keel", 24],
      ["Rollout", "Ben Ode", null],
      ["Renewal", "Cara Lin", null],
    ]);
  });

  it("stand in their stage's column, with their value in its own currency and what is next", () => {
    const { container } = drawSales(emptyReads("sales", { pages: PAGES }));
    expect(shelvesDrawn(container)).toContain("deals");
    expect([...container.querySelectorAll<HTMLElement>("[data-stage]")].map(columnOf)).toEqual([
      ["Contacted", ["Wingtip, Cara Lin"]],
      ["Replied", ["Keel, Dan Keel"]],
      ["Meeting", []],
      ["Negotiating", ["Fieldline, Ben Ode"]],
    ]);

    const rollout = screen.getByRole("button", { name: "Fieldline, Ben Ode" });
    expect(rollout).toHaveTextContent("Closes Dec 20");
    expect(rollout).toHaveTextContent(fmtAmount(52_000, "USD"));
    expect(rollout).toHaveAccessibleDescription(
      `Negotiating, Closes Dec 20, ${fmtAmount(52_000, "USD")}, Last touch Nov 10`,
    );

    const trial = screen.getByRole("button", { name: "Keel, Dan Keel" });
    expect(trial).toHaveTextContent("Quiet 24 days");
    expect(trial).toHaveTextContent(fmtAmount(8_000, "EUR"));
    expect(trial).toHaveAccessibleDescription(/^Gone quiet, Replied, .*Last touch 24 days ago$/);
    expect(container.textContent).not.toContain(fmtAmount(60_000, "USD"));
  });

  it("have the ladder's columns, then the CRM's own stages; or only its own", () => {
    const rows = dealsOf(PAGES, NOW, undefined);
    const own = rows.map((row) => ({ ...row, deal: { ...row.deal, stage: "Qualified" } }));
    expect(stagesOf([...rows, ...own])).toEqual([
      "contacted",
      "replied",
      "meeting",
      "negotiating",
      "qualified",
    ]);
    expect(stagesOf(own)).toEqual(["qualified"]);
    expect(worthOf(rows)).toBe(`${fmtAmount(82_000, "USD")} + ${fmtAmount(8_000, "EUR")}`);
  });

  /** Sales over an engine that keeps what Atlas is asked in the background. */
  function askable() {
    const asked: string[] = [];
    const engine = {
      state: "open",
      command: async (_name: string, { text }: { text: string }) => void asked.push(text),
      request: async () => undefined,
    };
    const reads = emptyReads("sales", { pages: PAGES });
    const drawn = draw(
      <>
        <BoardView
          reads={reads}
          shelves={boardShelves(reads)}
          offline={false}
          arrived={new Set()}
        />
        <ToastHost />
      </>,
      { engine: engine as never },
    );
    const stage = (name: string) => screen.getByRole("region", { name: new RegExp(`^${name}`) });
    return { ...drawn, asked, stage };
  }
  const MOVE =
    "Move the Wingtip deal “Renewal” to the Meeting stage, in my CRM if it is there and on its page.";

  it("move by the card's menu, M from the keyboard: Atlas is asked once, when Undo has run out", async () => {
    const user = userEvent.setup();
    const { asked, stage } = askable();
    const deal = screen.getByRole("button", { name: "Wingtip, Cara Lin" });
    act(() => deal.focus());
    await user.keyboard("m");
    await user.click(await screen.findByRole("menuitem", { name: "Meeting" }));
    expect(asked).toEqual([]);
    const moved = within(stage("Meeting")).getByRole("button", { name: "Wingtip, Cara Lin" });
    expect(moved).toHaveTextContent("Moving");
    await waitFor(() => expect(moved).toHaveFocus());
    expect(within(stage("Contacted")).queryByRole("button", { name: /^Wingtip/ })).toBeNull();
    await waitFor(() => expect(asked).toEqual([MOVE]), { timeout: 8_000 });
  }, 15_000);

  it("go back on Undo, and Atlas is asked nothing", async () => {
    const user = userEvent.setup();
    const { asked, stage } = askable();
    act(() => screen.getByRole("button", { name: "Wingtip, Cara Lin" }).focus());
    await user.keyboard("m");
    await user.click(await screen.findByRole("menuitem", { name: "Meeting" }));
    await user.click(await screen.findByRole("button", { name: /^Undo: Wingtip/ }));
    expect(within(stage("Contacted")).getByRole("button", { name: /^Wingtip/ })).toBeVisible();
    await new Promise((done) => setTimeout(done, 5_300));
    expect(asked).toEqual([]);
  }, 15_000);

  it("move by hand: dropped on a stage it goes there, and the press that dragged it opens nothing", async () => {
    const { asked, stage, navigator } = askable();
    const at = (name: string, left: number) => {
      stage(name).getBoundingClientRect = () => new DOMRect(left, 0, 216, 500);
    };
    at("Contacted", 0);
    at("Replied", 224);
    at("Meeting", 448);
    at("Negotiating", 672);
    const deal = screen.getByRole("button", { name: "Wingtip, Cara Lin" });
    const before = navigator.$nav.get();
    fireEvent.pointerDown(deal, { button: 0, clientX: 40, clientY: 60 });
    fireEvent.pointerMove(window, { clientX: 500, clientY: 80 });
    fireEvent.pointerUp(window, { clientX: 500, clientY: 80 });
    fireEvent.click(deal);
    const moved = within(stage("Meeting")).getByRole("button", { name: /^Wingtip/ });
    await waitFor(() => expect(moved).toHaveFocus());
    expect(asked).toEqual([]);
    expect(navigator.$nav.get()).toEqual(before);
  });

  it("go back where they were on Escape, or let go off the board", () => {
    const { asked } = askable();
    const deal = screen.getByRole("button", { name: "Wingtip, Cara Lin" });
    fireEvent.pointerDown(deal, { button: 0, clientX: 40, clientY: 60 });
    fireEvent.pointerMove(window, { clientX: 500, clientY: 80 });
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.pointerUp(window, { clientX: 500, clientY: 80 });
    fireEvent.pointerDown(deal, { button: 0, clientX: 40, clientY: 60 });
    fireEvent.pointerMove(window, { clientX: 4_000, clientY: 80 });
    fireEvent.pointerUp(window, { clientX: 4_000, clientY: 80 });
    expect(asked).toEqual([]);
  });

  it("count quiet days on the user's calendar, as Atlas noticed counts them", () => {
    const morning = Date.UTC(2026, 10, 13, 9, 0);
    drawSales(emptyReads("sales", { pages: PAGES, now: morning }));
    expect(screen.getByRole("button", { name: "Keel, Dan Keel" })).toHaveTextContent("24 days");
  });

  it("count quiet days in the user's own time zone, not this computer's", () => {
    // 3 pm UTC on Nov 13 on this computer's clock is already Nov 14 in Auckland.
    drawSales(emptyReads("sales", { pages: PAGES, zone: "Pacific/Auckland" }));
    expect(screen.getByRole("button", { name: "Keel, Dan Keel" })).toHaveTextContent("25 days");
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
    expect(row).toHaveAccessibleDescription(/Last touch Nov 12$/);
    expect(row).not.toHaveTextContent("Yesterday");
    expect(row).toHaveTextContent("Was due to close yesterday");
  });

  it("say no close date and Never for a deal with neither", () => {
    const { container } = drawSales(emptyReads("sales", { pages: PAGES }));
    const renewal = screen.getByRole("button", { name: "Wingtip, Cara Lin" });
    expect(renewal).not.toHaveTextContent("Closes");
    expect(renewal).toHaveAccessibleDescription(/^Contacted, .*Last touch Never$/);
    expect(container.innerHTML).not.toMatch(/text-grow|text-save/);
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
