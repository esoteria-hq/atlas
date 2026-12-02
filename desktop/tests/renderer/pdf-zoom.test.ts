// A PDF preview's zoom: fit to the pane's width, then larger or smaller in steps, within bounds.
import { describe, expect, it } from "vitest";
import { FIT, zoomIn, zoomOut } from "../../src/renderer/app/files/pdf-zoom";

describe("zooming a PDF preview", () => {
  it("starts fitting the width, and steps up or down from there", () => {
    expect(FIT).toBe(1);
    expect(zoomIn(FIT)).toBe(1.25);
    expect(zoomOut(FIT)).toBe(0.75);
    expect(zoomOut(zoomIn(FIT))).toBe(FIT);
  });

  it("stays between half and three times the width", () => {
    expect(zoomOut(0.5)).toBe(0.5);
    expect(zoomIn(3)).toBe(3);
  });
});
