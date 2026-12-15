// A Canvas's frame page carries the kit's runtime and the compiled module inline, served sealed.
import { expect, it } from "vitest";
import { LIGHT } from "../../src/canvas/kit/theme";
import { stylesheet } from "../../src/canvas/kit/styles";
import { canvasPage } from "../../src/main/canvas-frames";

it("puts the runtime before the module and mounts it in the theme asked for", () => {
  const page = canvasPage("window.AtlasCanvas = {};", "exports.default = 1;", "dark");

  expect(page.indexOf("window.AtlasCanvas = {};")).toBeLessThan(page.indexOf("exports.default"));
  expect(page).toContain('<html lang="en" data-theme="dark">');
  expect(page).toContain('}, {"theme":"dark","sources":{},"pictures":{}});</script>');
});

it("mounts a Canvas with its live sources' values, a closing tag in one kept inside its script", () => {
  const sources = { deals: { value: "</script><script>alert(1)", asOf: 1 } };

  const page = canvasPage("", "exports.default = 1;", "light", { sources });

  expect(page).toContain('"deals":{"value":"<\\/script><script>alert(1)","asOf":1}');
  expect(page).not.toContain("</script><script>alert(1)");
});

it("keeps a module's own closing script tag from ending its script", () => {
  const page = canvasPage("", 'const words = "</script><script>alert(1)</script>";', "light");

  expect(page).not.toContain("</script><script>alert(1)");
  expect(page).toContain('"<\\/script><script>alert(1)<\\/script>"');
});

it("forwards shared and initialScrollY into MountOptions when provided", () => {
  const page = canvasPage("", "exports.default = 1;", "light", {
    shared: true,
    initialScrollY: 240,
  });

  expect(page).toContain('"shared":true');
  expect(page).toContain('"initialScrollY":240');
});

it("includes interactive kit classes and light print rules in the kit stylesheet", () => {
  const css = stylesheet(LIGHT);

  for (const cls of [".ac-map", ".ac-viz", ".ac-scene3d", ".ac-routine-btn", ".ac-action-btn"]) {
    expect(css).toContain(cls);
  }
  expect(css).toContain("@media print");
  expect(css).toContain("break-inside: avoid");
  expect(css).toContain(".ac-routine-btn");
});
