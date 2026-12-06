// Person and vendor tiles (FIX-SPEC-AREAS 4.2, 6): Sales' people and Operations' vendors in their
// order, each drawn with the Rolodex's own initials, money words and last-touch words.
import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { boardShelves } from "../../src/renderer/app/work/board";
import { peopleOf, vendorsOf } from "../../src/renderer/app/work/board/board-data";
import { PersonTile } from "../../src/renderer/app/work/board/PersonTile";
import { fmtAmount, initials, touchWords } from "../../src/renderer/app/rolodex";
import { draw, emptyReads, must, NOW, openDeal, page } from "./board-fixtures";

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

describe("a person tile", () => {
  it("draws the Rolodex's own face, role, waiting words and deal, and its last touch raised", async () => {
    const user = userEvent.setup();
    const entry = page("people/dana-ortiz.md", { user_owes: 1, ...deal(18_000) });
    let opened = 0;
    draw(<PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => (opened += 1)} />);
    const tile = screen.getByRole("button", { name: "Dana Ortiz" });
    expect(tile).toHaveTextContent(initials("Dana Ortiz"));
    expect(tile).toHaveTextContent("VP Sales · Acme");
    expect(tile).toHaveTextContent("You owe 1 thing");
    expect(tile).toHaveTextContent(fmtAmount(18_000, "USD"));
    await user.hover(tile);
    expect(screen.getByText(touchWords(entry, NOW, undefined))).toBeVisible();
    await user.click(tile);
    expect(opened).toBe(1);
  });

  it("draws a deal in ink, never in a book's colour", () => {
    const { container } = draw(
      <PersonTile
        entry={page("people/dana-ortiz.md", deal(18_000))}
        now={NOW}
        zone={undefined}
        onOpen={() => {}}
      />,
    );
    expect(container.innerHTML).not.toMatch(/text-grow|text-save|bg-grow|bg-save/);
  });

  it("says who wrote last when nothing is owed", () => {
    draw(
      <PersonTile
        entry={page("people/sam-lee.md", { waiting_on_user: true })}
        now={NOW}
        zone={undefined}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Sam Lee" })).toHaveTextContent("Waiting on you");
  });

  it("counts what is owed in the app's own word (E-6)", () => {
    draw(
      <PersonTile
        entry={page("people/sam-lee.md", { user_owes: 3 })}
        now={NOW}
        zone={undefined}
        onOpen={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Sam Lee" })).toHaveTextContent("You owe 3 things");
  });

  it("is never a name alone: with no role, the last touch at rest (E-2)", () => {
    const entry = page("companies/globex.md", { tab: "vendors", title: null, company_name: null });
    draw(<PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => {}} />);
    expect(screen.getByRole("button", { name: "Globex" })).toHaveTextContent(
      touchWords(entry, NOW, undefined),
    );
  });

  it("leads with a 40 px face beside the name (V-R28), and says the last touch whenever it is raised (V-R6, V-R3)", () => {
    const entry = page("people/dana-ortiz.md", { waiting_on_user: true });
    const { container } = draw(
      <PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => {}} />,
    );
    const face = must(container.querySelector("[data-face]"));
    expect(face).toHaveClass("size-10");
    expect(face).toHaveAttribute("data-tile-visual");
    expect(screen.getByRole("button", { name: "Dana Ortiz" })).toHaveAccessibleDescription(
      expect.stringContaining(touchWords(entry, NOW, undefined)),
    );
  });

  it("shows the last touch at its foot at rest when nothing waits (the end review)", () => {
    const entry = page("people/sarah-chen.md", {
      title: "VP Eng",
      company_name: "Wingtip",
      open_deal: openDeal(9_500),
    });
    const { container } = draw(
      <PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => {}} />,
    );
    const tile = screen.getByRole("button", { name: "Sarah Chen" });
    expect(tile).toHaveTextContent(`VP Eng · Wingtip${touchWords(entry, NOW, undefined)}`);
    // At rest, so not again in the raised caption.
    fireEvent.focus(tile);
    expect(container.querySelector("[data-tile-caption]")).toHaveTextContent("");
  });

  it("keeps waiting words at its foot, and the last touch on the raised caption, when both fit", () => {
    const entry = page("people/dana-ortiz.md", { waiting_on_user: true });
    const { container } = draw(
      <PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => {}} />,
    );
    const tile = screen.getByRole("button", { name: "Dana Ortiz" });
    expect(tile).toHaveTextContent("Waiting on you");
    expect(tile).not.toHaveTextContent(touchWords(entry, NOW, undefined));
    // Keyboard focus raises it (8.3 H14: keyboard-led, the tile holding focus).
    document.documentElement.dataset.keyboard = "";
    fireEvent.focus(tile);
    expect(container.querySelector("[data-tile-caption]")).toHaveTextContent(
      touchWords(entry, NOW, undefined),
    );
    delete document.documentElement.dataset.keyboard;
  });

  it("says the last touch once when there is no role and nothing waits", () => {
    const entry = page("companies/globex.md", { tab: "vendors", title: null, company_name: null });
    draw(<PersonTile entry={entry} now={NOW} zone={undefined} onOpen={() => {}} />);
    const touch = touchWords(entry, NOW, undefined);
    expect(screen.getAllByText(touch)).toHaveLength(1);
  });

  it("says the last touch on the user's own calendar, not this computer's", () => {
    // Nov 13 3 pm UTC on this computer's clock is Nov 14 in Auckland: Nov 12 is two days back
    // there.
    const entry = page("companies/globex.md", {
      tab: "vendors",
      title: null,
      company_name: null,
      last_touch: "2026-11-12",
    });
    const { container } = draw(
      <PersonTile entry={entry} now={NOW} zone="Pacific/Auckland" onOpen={() => {}} />,
    );
    expect(container).toHaveTextContent("Last in touch Nov 12");
    expect(container).not.toHaveTextContent("Yesterday");
  });
});
