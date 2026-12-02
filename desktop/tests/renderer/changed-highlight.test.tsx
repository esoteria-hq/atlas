// The "Changed in this revision" highlight on a card's words (Fable 2026-11-13): the quiet fill,
// paper-3, never plum, which is Atlas working and nothing else. It measured stronger than the plum
// it replaced (L* 6.67 under the card's white, was 5.48; audit/BRAND-LEDGER.md section 8).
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
