// R99: one row height for one-line rows, and a fold row is a row. Every fold (`5 more today`,
// `Behind the scenes`, `Show earlier`, `This week`, `How long documents stay`, `Everything Atlas
// knows`, a person list's `2 more`) is the one FoldRow: an `li` marked `data-fold-row`, its button
// a roving row whose line is at least 44 px (`min-h-11`), in `text-meta`.
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FoldRow, HomeMore } from "../../src/renderer/app/home";
import { ShowEarlier } from "../../src/renderer/app/trail/TrailList";

const isFoldRow = (button: HTMLElement) => {
  expect(button.closest("li")).toHaveAttribute("data-fold-row");
  expect(button).toHaveAttribute("data-roving");
  expect(button).toHaveClass("text-meta");
  expect(button.querySelector(":scope > div")).toHaveClass("min-h-11");
};

describe("the fold row", () => {
  it("Home's `5 more today` is the fold row, with its arrow", () => {
    render(
      <ul>
        <HomeMore words="5 more today" onOpen={vi.fn()} />
      </ul>,
    );
    const row = screen.getByRole("button", { name: /5 more today/ });
    isFoldRow(row);
    expect(row).toHaveTextContent("→");
  });

  it("a fold that opens in place carries its chevron and aria-expanded", () => {
    render(
      <ul>
        <FoldRow words="Behind the scenes · 7" expanded={false} onOpen={vi.fn()} />
      </ul>,
    );
    const row = screen.getByRole("button", { name: /Behind the scenes/ });
    isFoldRow(row);
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(row).not.toHaveTextContent("→");
    expect(row.querySelector("svg")).not.toBeNull();
  });

  it("What Atlas did's Show earlier is the fold row, not a pill", () => {
    render(
      <ul>
        <ShowEarlier state="idle" offline={false} onShow={vi.fn()} />
      </ul>,
    );
    const row = screen.getByRole("button", { name: "Show earlier" });
    isFoldRow(row);
    expect(row).not.toHaveAttribute("data-variant");
  });
});
