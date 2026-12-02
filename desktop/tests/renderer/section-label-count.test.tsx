// R77: one way to write a label's count. SectionLabel draws the dot itself: the label, the `after`
// words if any, one dot with the same gap on both sides, then the number. No caller prints its own.
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SectionLabel } from "../../src/renderer/components/page";

describe("a label's count", () => {
  it.each([
    ["Home's Today", <SectionLabel count={7}>Today</SectionLabel>, "Today · 7"],
    [
      "Needs you's Today",
      <SectionLabel said="ready for your yes" count={16}>
        Today
      </SectionLabel>,
      "Today ready for your yes · 16",
    ],
    [
      "Needs you's Now",
      <SectionLabel after="Atlas is stopped" tone="stopped" count={1}>
        Now
      </SectionLabel>,
      "Now Atlas is stopped · 1",
    ],
  ])("%s reads with one dot drawn by the label", (_, label, said) => {
    const { container } = render(label);
    const heading = container.querySelector("[data-section-label]");
    // Each part of the row, its own spans' words joined by a space.
    const words = (part: Element): string =>
      part.children.length
        ? [...part.childNodes]
            .map((node) => (node instanceof Element ? words(node) : (node.textContent ?? "")))
            .map((text) => text.trim())
            .filter(Boolean)
            .join(" ")
        : (part.textContent ?? "").trim();
    const parts = [...(heading?.children ?? [])].map(words).filter(Boolean);
    expect(parts.join(" ")).toBe(said);
    expect(heading?.textContent?.match(/·/g)).toHaveLength(1);
    // The dot sits in the count's own group, 6 px from the number, 6 px from what comes before.
    const count = heading?.querySelector("[data-label-count]");
    expect(count?.className).toContain("gap-1.5");
    expect(count?.className).toContain("-ml-0.5");
    expect(heading?.className).toContain("gap-2");
  });

  // R84: words read, not drawn, are inside the label's own span: the heading's row holds the label
  // and the count only, so no hidden item takes a gap before the dot.
  it("keeps words for the screen reader out of the row's gaps", () => {
    const { container } = render(
      <SectionLabel said="ready for your yes" count={16}>
        Today
      </SectionLabel>,
    );
    const heading = container.querySelector("[data-section-label]");
    expect(heading?.children).toHaveLength(2);
    expect(heading?.firstElementChild?.textContent).toBe("Today ready for your yes");
    expect(heading?.firstElementChild?.querySelector(".sr-only")).toHaveTextContent(
      "ready for your yes",
    );
  });

  it("draws no dot without a count", () => {
    const { container } = render(<SectionLabel after="ready">Today</SectionLabel>);
    expect(container.textContent).not.toContain("·");
  });
});
