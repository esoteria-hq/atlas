// Behavior tests for Atlas OpenUI inline visual blocks inside Markdown.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Markdown } from "../../src/renderer/components/markdown";

function openUiFence(source: string): string {
  return `\`\`\`openui\n${source.trim()}\n\`\`\``;
}

describe("OpenUiBlock inside Markdown", () => {
  it("renders interactive Tabs, Charts, Metrics, Tables, Timeline, Callout, and Checklist", () => {
    const source = `
root = Card([header, tabs])
header = Header("Sunset shift & Jan-Feb outlook", "Mountain View compared with Bengaluru")
tabs = Tabs([tab1, tab2, tab3])
tab1 = Tab("Sunset shift", [chart, tbl])
chart = LineChart(["Dec 28", "Jan 30", "Feb 27", "Mar 14"], [sunsetSeries], "h", "Includes DST")
sunsetSeries = Series("Sunset", [17, 17.5, 18, 19.2])
tbl = Table(["Date", "Sunset"], [["Today", "4:58 pm"], ["Mar 14", "7:14 pm"]])
tab2 = Tab("vs Bengaluru", [metrics, bars])
metrics = Row([m1, m2])
m1 = Metric("Mountain View", "16° / 7°", "Wet winter")
m2 = Metric("Bengaluru", "28° / 15°", "Dry season")
bars = BarChart(["Afternoon high", "Rainy days"], [mvSeries, blrSeries])
mvSeries = Series("Mountain View", [16, 9])
blrSeries = Series("Bengaluru", [28, 0.5])
tab3 = Tab("Plan", [tl, note, list])
tl = Timeline([step1])
step1 = TimelineItem("10 am", "Walk Embarcadero", "Clear sky window")
note = Callout("Saturday Jan 2 is the driest day.", "Best window")
list = Checklist(["Waterproof jacket", "Warm layer"])
`;
    const { container } = render(<Markdown text={openUiFence(source)} />);

    expect(container.querySelector("[data-openui-block]")).toBeTruthy();
    expect(screen.getByText("Sunset shift & Jan-Feb outlook")).toBeTruthy();
    expect(screen.getByText("4:58 pm")).toBeTruthy();
    expect(screen.getByText("7:14 pm")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "vs Bengaluru" }));
    expect(screen.getByText("16° / 7°")).toBeTruthy();
    expect(screen.getByText("28° / 15°")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "Plan" }));
    expect(screen.getByText("Walk Embarcadero")).toBeTruthy();
    expect(screen.getByText(/Saturday Jan 2/)).toBeTruthy();

    const checkbox = screen.getByRole("checkbox", { name: "Waterproof jacket" });
    expect(checkbox.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(checkbox);
    expect(checkbox.getAttribute("aria-checked")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Code" }));
    expect(container.querySelector("code.language-openui")?.textContent).toContain("root = Card");
    fireEvent.click(screen.getByRole("button", { name: "Visual" }));
    expect(screen.getByText("Sunset shift & Jan-Feb outlook")).toBeTruthy();
  });

  it("renders progressively while streaming and falls back to code when invalid", () => {
    const partial = `root = Card([Header("Partial heading")])\n`;
    const { container, rerender } = render(<Markdown text={openUiFence(partial)} streaming />);
    expect(screen.getByText("Partial heading")).toBeTruthy();

    rerender(<Markdown text={openUiFence("not valid openui at all")} streaming />);
    expect(container.querySelector("[data-openui-streaming]")).toBeTruthy();

    rerender(<Markdown text={openUiFence("not valid openui at all")} streaming={false} />);
    expect(container.querySelector("code.language-openui")).toBeTruthy();
    expect(container.querySelector("[data-openui-block]")).toBeNull();
  });
});
