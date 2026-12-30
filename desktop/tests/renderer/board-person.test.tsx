// Person and vendor tiles: Sales' people and Operations' vendors, with the Rolodex's initials and
// words.
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { RolodexPageEntry } from "../../src/contract/generated";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import { peopleOf, vendorsOf } from "../../src/renderer/app/work/board/board-data";
import { fmtAmount } from "../../src/renderer/app/rolodex";
import { draw, emptyReads, must, openDeal, page } from "./board-fixtures";

const deal = (amount: number) => ({ open_deal: openDeal(amount) });

describe("Sales' people", () => {
  it("are prospects and clients who wait on the user, are owed or have a deal, in order", () => {
    const pages = [
      page("people/quiet-one.md"),
      page("people/small-deal.md", deal(9_500)),
      page("people/big-deal.md", deal(42_000)),
      page("people/waiting.md", { waiting_on_user: true }),
      page("people/owed.md", { user_owes: 1, updated: "2026-11-01" }),
      page("people/a-vendor.md", { tab: "vendors", waiting_on_user: true }),
      page("companies/acme.md", { tab: "clients", ...deal(80_000) }),
    ];
    expect(peopleOf(pages).map((p) => p.path)).toEqual([
      "people/waiting.md",
      "people/owed.md",
      "people/big-deal.md",
      "people/small-deal.md",
    ]);
  });

  it("are drawn on Sales only", () => {
    const pages = [page("people/waiting.md", { waiting_on_user: true })];
    expect(boardShelves(emptyReads("sales", { pages })).people).toHaveLength(1);
    expect(boardShelves(emptyReads("marketing", { pages })).people).toHaveLength(0);
  });
});

describe("Operations' vendors", () => {
  it("are people or companies on the vendors tab, those the user owes first, then the newer", () => {
    const pages = [
      page("companies/wingtip.md", { tab: "vendors", updated: "2026-11-01" }),
      page("people/sam-lee.md", { tab: "vendors", updated: "2026-11-12" }),
      page("companies/globex.md", { tab: "vendors", user_owes: 2, updated: "2026-10-01" }),
      page("people/dana-ortiz.md", { tab: "prospects" }),
    ];
    expect(vendorsOf(pages).map((p) => p.path)).toEqual([
      "companies/globex.md",
      "people/sam-lee.md",
      "companies/wingtip.md",
    ]);
  });
});

describe("a person's card on a board", () => {
  function drawOne(entry: RolodexPageEntry, zone?: string, engine?: unknown) {
    const reads = emptyReads("sales", { pages: [entry], zone });
    return draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
      engine ? { engine: engine as never } : {},
    );
  }
  const card = (container: HTMLElement) =>
    must(container.querySelector<HTMLElement>("[data-shelf=people] .person-card"));

  it("is People's own card, in People's words, and opens their page", async () => {
    const user = userEvent.setup();
    const { container, navigator } = drawOne(
      page("people/dana-ortiz.md", { user_owes: 1, ...deal(18_000) }),
    );
    expect(card(container)).toHaveTextContent("You owe 1 thing");
    expect(card(container)).toHaveTextContent("VP Sales");
    expect(card(container)).toHaveTextContent(fmtAmount(18_000, "USD"));
    await user.click(within(card(container)).getByRole("button", { name: /^Dana Ortiz/ }));
    expect(navigator.$nav.get()).toMatchObject({ id: "people/dana-ortiz.md" });
  });

  it("says a reply is waited for as People says it", () => {
    const { container } = drawOne(page("people/sam-lee.md", { waiting_on_user: true }));
    expect(card(container)).toHaveTextContent("Waiting for your reply");
  });

  it("asks Atlas for a draft from the card's key", async () => {
    const asked: string[] = [];
    const engine = {
      state: "open",
      command: async (_name: string, { text }: { text: string }) => void asked.push(text),
      request: async () => undefined,
    };
    const user = userEvent.setup();
    const { container } = drawOne(
      page("people/dana-ortiz.md", { waiting_on_user: true }),
      undefined,
      engine,
    );
    await user.hover(card(container));
    fireEvent.click(await screen.findByRole("button", { name: /Draft a reply/ }));
    expect(asked).toEqual(["Draft a reply (Dana Ortiz, People page people/dana-ortiz.md)"]);
  });
});
