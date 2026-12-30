// GeoMap zoom keeps pan centered under StrictMode and respects regional viewBox bounds.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { GeoMap } from "../../src/canvas/kit/maps";

afterEach(() => {
  cleanup();
});

function viewBoxOf(svg: Element): number[] {
  return (svg.getAttribute("viewBox") ?? "").split(/\s+/).map(Number);
}

describe("GeoMap zoomBy", () => {
  it("centers the viewport once per zoom step under StrictMode", () => {
    render(
      <StrictMode>
        <GeoMap region="world" />
      </StrictMode>,
    );

    const svg = screen.getByRole("img", { name: "Geographic map" });
    expect(viewBoxOf(svg)).toEqual([0, 0, 720, 360]);

    fireEvent.click(screen.getByRole("button", { name: "Zoom in map" }));

    expect(viewBoxOf(svg)).toEqual([72, 36, 576, 288]);
  });

  it("preserves negative pan offsets and clamps upper bounds relative to regional base", () => {
    render(<GeoMap region="europe" />);

    const svg = screen.getByRole("img", { name: "Geographic map" });
    // Europe base viewBox is x=332, y=30, w=116, h=95.
    expect(viewBoxOf(svg)).toEqual([332, 30, 116, 95]);

    svg.getBoundingClientRect = () =>
      ({
        left: 0,
        top: 0,
        right: 116,
        bottom: 95,
        width: 116,
        height: 95,
        x: 0,
        y: 0,
        toJSON: () => ({}),
      }) as DOMRect;

    // Drag right/down by (100, 20) to pan west/north into negative pan offsets (-100, -20).
    fireEvent.pointerDown(svg, { button: 0, pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(svg, { pointerId: 1, clientX: 200, clientY: 120 });
    fireEvent.pointerUp(svg, { pointerId: 1 });
    expect(viewBoxOf(svg)).toEqual([232, 10, 116, 95]);

    // Zooming in by 1.25x centers around (232 + 58, 10 + 47.5) without snapping pan back to 0.
    fireEvent.click(screen.getByRole("button", { name: "Zoom in map" }));
    expect(viewBoxOf(svg)).toEqual([243.6, 19.5, 92.8, 76]);

    // Pan all the way to the east edge while zoomed in (max pan.x = 720 - 332 - 92.8 = 295.2),
    // then zoom back out to 1x and drag slightly west: pan must not exceed 720 - 332 - 116 = 272.
    fireEvent.pointerDown(svg, { button: 0, pointerId: 2, clientX: 1000, clientY: 50 });
    fireEvent.pointerMove(svg, { pointerId: 2, clientX: 0, clientY: 50 });
    fireEvent.pointerUp(svg, { pointerId: 2 });
    expect(viewBoxOf(svg)[0]).toBeCloseTo(627.2, 2);

    fireEvent.click(screen.getByRole("button", { name: "Zoom out map" }));
    expect(viewBoxOf(svg)[0]).toBeCloseTo(604, 2);

    // Dragging 10 units right (panning west) should immediately move vx west by 10 to 594.
    fireEvent.pointerDown(svg, { button: 0, pointerId: 3, clientX: 100, clientY: 50 });
    fireEvent.pointerMove(svg, { pointerId: 3, clientX: 110, clientY: 50 });
    fireEvent.pointerUp(svg, { pointerId: 3 });
    expect(viewBoxOf(svg)[0]).toBeCloseTo(594, 2);
  });
});
