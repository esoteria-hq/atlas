// The "Changed in this revision" highlight on a card's words: the quiet paper-3 fill, never plum.
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { Changed } from "../../src/renderer/app/approvals/card-parts";

it("highlights changed words on the quiet fill, never plum", () => {
  render(
    <>
      <Changed>Sun, Nov 15, 11:00 am</Changed>
      <Changed block>Q1 numbers for 40 more seats.</Changed>
    </>,
  );
  for (const words of ["Sun, Nov 15, 11:00 am", "Q1 numbers for 40 more seats."]) {
    const mark = screen.getByText(words).closest("mark");
    expect(mark).toHaveClass("bg-paper-3", "text-ink");
    expect(mark?.className).not.toMatch(/work/);
  }
});
