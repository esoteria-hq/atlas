// Figure tiles: Grow and Save figures render in Ink with each book's dot and word (Hard Dollar
// Ink Rule); two currencies are two tiles, never added. Finance's money picture (`finance.picture`)
// in ink: four quiet placeholders while the apps are read, then each figure in each currency, read
// when and from which apps, and an app that didn't answer named.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { boardShelves, BoardView } from "../../src/renderer/app/work/board";
import type { FinancePicture } from "../../src/contract/generated";
import { clockOf } from "../../src/renderer/lib/time";
import {
  FigureTile,
  figuresOf,
  type PictureRead,
  picturesOf,
} from "../../src/renderer/app/work/board/FigureTile";
import { draw, emptyReads, must } from "./board-fixtures";

const MONEY = {
  realized: false,
  figures: [
    { book: "save" as const, currency: "USD", amount_cents: 2_250_000 },
    { book: "grow" as const, currency: "EUR", amount_cents: 120_000 },
    { book: "grow" as const, currency: "USD", amount_cents: 8_400_000 },
  ],
};

const READ_AT = 1_794_000_000;
const PICTURE: FinancePicture = {
  cash: {
    amounts: [
      { currency: "USD", amount_minor: 7_312_500, apps: ["Stripe"] },
      { currency: "EUR", amount_minor: 90_000, apps: ["Stripe"] },
    ],
    apps: ["Stripe"],
  },
  owed_to_you: {
    amounts: [
      { currency: "USD", amount_minor: 850_050, apps: ["QuickBooks", "Xero"] },
      { currency: "JPY", amount_minor: 120_000, apps: ["Xero"] },
    ],
    apps: ["QuickBooks", "Xero"],
  },
  overdue: {
    amounts: [{ currency: "USD", amount_minor: 650_050, apps: ["QuickBooks", "Xero"] }],
    apps: ["QuickBooks", "Xero"],
  },
  spent_this_month: { amounts: [], apps: ["QuickBooks"] },
  read_at: READ_AT,
  failed: [],
  cut: [],
};

describe("figure tiles", () => {
  it("are one a book and currency, Grow first, never added across currencies", () => {
    expect(figuresOf(MONEY).map((f) => f.id)).toEqual(["grow:EUR", "grow:USD", "save:USD"]);
  });

  it("draws Grow and Save figures in Ink, each with its book dot and what it is", () => {
    const [growEur, grow, save] = figuresOf(MONEY);
    const { container } = draw(
      <>
        <FigureTile figure={must(grow)} onOpen={() => {}} />
        <FigureTile figure={must(save)} onOpen={() => {}} />
        <FigureTile figure={must(growEur)} onOpen={() => {}} />
      </>,
    );
    const figures = [...container.querySelectorAll("[data-figure]")];
    expect(figures[0]).toHaveClass("text-ink");
    expect(figures[0]).not.toHaveClass("text-grow");
    expect(figures[0]).toHaveTextContent("$84,000");
    expect(figures[1]).toHaveClass("text-ink");
    expect(figures[1]).not.toHaveClass("text-save");
    expect(figures[2]).toHaveTextContent("€1,200");
    expect(container.querySelectorAll(".bg-grow")).toHaveLength(2);
    expect(container.querySelectorAll(".bg-save")).toHaveLength(1);
    expect(screen.getByRole("button", { name: "To earn, $84,000" })).toHaveAccessibleDescription(
      "In all areas",
    );
  });

  it("say earned this month once anything was", () => {
    const [grow] = figuresOf({ ...MONEY, realized: true });
    draw(<FigureTile figure={must(grow)} onOpen={() => {}} />);
    expect(
      screen.getByRole("button", { name: "Earned this month, €1,200" }),
    ).toHaveAccessibleDescription("In all areas");
  });
});

describe("the money picture (finance.picture)", () => {
  const tiles = () => screen.getAllByRole("button").filter((b) => b.hasAttribute("data-tile-id"));
  const labels = () => tiles().map((b) => b.getAttribute("aria-label"));
  const board = (picture: PictureRead | null) => {
    const reads = emptyReads("finance", { picture });
    return draw(
      <BoardView reads={reads} shelves={boardShelves(reads)} offline={false} arrived={new Set()} />,
    );
  };

  it("draws nothing where it isn't asked: off Finance, or with no money app connected", () => {
    expect(picturesOf(null)).toEqual([]);
    expect(boardShelves(emptyReads("finance")).money).toEqual([]);
  });

  it("is four quiet placeholders while the apps are read, with no figure and no light", () => {
    const { container } = board({ state: "reading" });
    expect(tiles().map((b) => b.getAttribute("aria-label"))).toEqual([
      "Cash, reading",
      "Owed to you, reading",
      "Overdue, reading",
      "Spent this month, reading",
    ]);
    expect(container.querySelectorAll("[data-figure-reading]")).toHaveLength(4);
    expect(container.querySelector("[data-figure]")).toBeNull();
    expect(container.querySelector(".dot-light, [data-lit]")).toBeNull();
    expect(screen.queryByRole("button", { name: "Read again" })).toBeNull();
  });

  it("draws each figure in each currency in ink, never added across them, read when and from where", () => {
    const { container } = board({ state: "read", picture: PICTURE, again: false });
    expect(labels()).toEqual([
      "Cash, $73,125",
      "Cash, €900",
      "Owed to you, $8,500.50",
      "Owed to you, ¥120,000",
      "Overdue, $6,500.50",
      "Spent this month, None",
    ]);
    const read = `Read ${clockOf(new Date(READ_AT * 1000))} from QuickBooks and Xero`;
    expect(tiles()[2]).toHaveAccessibleDescription(read);
    expect(within(must(tiles()[2])).getByText(read)).toBeInTheDocument();
    expect(tiles()[0]).toHaveAccessibleDescription(/ from Stripe$/);
    expect(container.innerHTML).not.toMatch(/text-grow|text-save/);
    expect(screen.getByRole("button", { name: "Read again" })).toBeEnabled();
    // Read together, said together: every figure at once, never cut to a row behind `All N`.
    expect(screen.queryByRole("button", { name: /^All \d+$/ })).toBeNull();
    expect(container.querySelector("[data-picture-failed]")).toBeNull();
  });

  it("names on each amount only the apps that gave its currency", () => {
    board({ state: "read", picture: PICTURE, again: false });
    expect(
      screen.getByRole("button", { name: "Owed to you, ¥120,000" }),
    ).toHaveAccessibleDescription(`Read ${clockOf(new Date(READ_AT * 1000))} from Xero`);
  });

  it("leaves out a figure no app answered for, and names an app that didn't answer", () => {
    board({
      state: "read",
      again: false,
      picture: {
        ...PICTURE,
        spent_this_month: { amounts: [], apps: [] },
        failed: ["QuickBooks"],
      },
    });
    expect(labels()).not.toContain("Spent this month, None");
    expect(
      screen.getByText("QuickBooks didn't answer, so its figures are left out."),
    ).toBeInTheDocument();
  });

  it("says when an app had more unpaid invoices than the picture reads", () => {
    const { container } = board({
      state: "read",
      again: false,
      picture: { ...PICTURE, cut: ["QuickBooks"] },
    });
    expect(container.querySelector("[data-picture-cut]")).toHaveTextContent(
      "Owed and overdue count only the newest 1,000 unpaid invoices from QuickBooks.",
    );
  });

  it("keeps the figures while the user's refresh reads them again", () => {
    board({ state: "read", picture: PICTURE, again: true });
    expect(tiles()[0]).toHaveAccessibleName("Cash, $73,125");
    expect(screen.getByRole("button", { name: "Reading…" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });
});

describe("the figure at display size", () => {
  it("is one display step larger, its own text box the drawn thing", () => {
    const [grow] = figuresOf(MONEY);
    const { container } = draw(<FigureTile figure={must(grow)} onOpen={() => {}} />);
    const figure = must(container.querySelector("[data-figure]"));
    expect(figure).toHaveClass("text-hero");
    expect(figure).toHaveAttribute("data-tile-visual");
    expect(figure.tagName).toBe("SPAN");
    expect(figure.parentElement).not.toHaveAttribute("data-tile-visual");
  });
});
