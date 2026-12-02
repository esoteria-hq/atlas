// Focus rings follow the Tab key: the window is keyboard-led from a Tab until the next pointer press.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, expect, it } from "vitest";
import { ringsFollowTab } from "../../src/renderer/lib/keyboard-focus";

let stop = () => {};
afterEach(() => stop());

const led = () => document.documentElement.hasAttribute("data-keyboard");

it("a Tab shows focus rings, and a click or another key never does", () => {
  stop = ringsFollowTab();
  window.dispatchEvent(new KeyboardEvent("keydown", { key: "Meta" }));
  window.dispatchEvent(new KeyboardEvent("keydown", { key: "4", metaKey: true, shiftKey: true }));
  expect(led()).toBe(false);
  window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab" }));
  expect(led()).toBe(true);
  window.dispatchEvent(new Event("pointerdown"));
  expect(led()).toBe(false);
});

it("the arrows, Home and End show focus rings too, but not while typing in a field", () => {
  stop = ringsFollowTab();
  const field = document.body.appendChild(document.createElement("input"));
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
  expect(led()).toBe(false);
  for (const key of ["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"]) {
    window.dispatchEvent(new Event("pointerdown"));
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
    expect(led()).toBe(true);
  }
  field.remove();
});

// Q30: the walking keys stay exactly these seven. Escape and the page keys move no focus anywhere
// but the month (which gives its day a shown focus itself), so pressed away from the month they
// leave the window as it was.
it("the walking keys are exactly Tab, the four arrows, Home and End; Escape and the page keys are not", () => {
  const source = readFileSync(
    join(import.meta.dirname, "../../src/renderer/lib/keyboard-focus.ts"),
    "utf8",
  );
  const list = source.match(/const WALKING_KEYS = new Set\(\[([^\]]*)\]\)/)?.[1] ?? "";
  expect([...list.matchAll(/"([^"]+)"/g)].map(([, key]) => key).sort()).toEqual(
    ["ArrowDown", "ArrowLeft", "ArrowRight", "ArrowUp", "End", "Home", "Tab"].sort(),
  );
  stop = ringsFollowTab();
  for (const key of ["Escape", "PageUp", "PageDown"]) {
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
    expect(led()).toBe(false);
  }
});
