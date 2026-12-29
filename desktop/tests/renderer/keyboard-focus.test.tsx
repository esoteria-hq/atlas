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
