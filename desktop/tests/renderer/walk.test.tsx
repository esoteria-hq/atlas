// A page that goes sideways: named groups on one lane, moved by a wheel, the arrows and the rule.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Walk, WalkGroup } from "../../src/renderer/components/walk";
import { $walked } from "../../src/renderer/store/walked";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** Ten things of 200 px on a lane 800 wide, measured as a browser would. */
function lane(within?: HTMLElement) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(2000);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener() {},
    removeEventListener() {},
  }));
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const lane = this.closest("[data-walk-lane]");
    const at = [...(lane?.querySelectorAll("[data-walk-item]") ?? [])].indexOf(this);
    const left = at < 0 ? 0 : at * 200 - (lane?.scrollLeft ?? 0);
    return new DOMRect(left, 0, at < 0 ? 800 : 190, 100);
  });
  vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    const all = [...(this.closest("[data-walk-lane]")?.querySelectorAll("[data-walk-item]") ?? [])];
    return Math.max(0, all.indexOf(this)) * 200;
  });
  render(
    <Walk label="Everyone">
      <WalkGroup name="Your move" count={10}>
        {Array.from({ length: 10 }, (_, i) => (
          <button key={i} type="button" data-walk-item="amber">
            Person {i}
          </button>
        ))}
      </WalkGroup>
    </Walk>,
    within && { container: within.appendChild(document.createElement("div")) },
  );
  return screen.getByRole("region", { name: "Everyone" });
}

it("names its lane and each group, with its count", () => {
  lane();
  expect(screen.getByRole("heading", { name: "Your move · 10" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Your move" })).toBeInTheDocument();
});

it("goes along with a wheel, and says how far to the world behind the page", () => {
  const node = lane();
  fireEvent.wheel(node, { deltaY: 100 });
  expect(node.scrollLeft).toBe(140);
  fireEvent.scroll(node);
  expect($walked.get()).toBe(140);
});

it("goes along with a wheel turned over the page's head too", () => {
  const page = document.createElement("main");
  const head = page.appendChild(document.createElement("h1"));
  document.body.append(page);
  const node = lane(page);
  fireEvent.wheel(head, { deltaY: 100 });
  expect(node.scrollLeft).toBe(140);
  page.remove();
});

it("steps to the next thing's edge with the arrows, never between two", () => {
  const node = lane();
  act(() => node.focus());
  fireEvent.keyDown(node, { key: "ArrowRight" });
  expect(node.scrollLeft).toBe(200);
  fireEvent.keyDown(node, { key: "ArrowRight" });
  expect(node.scrollLeft).toBe(400);
  fireEvent.keyDown(node, { key: "ArrowLeft" });
  expect(node.scrollLeft).toBe(200);
});

it("leaves the arrows to a field and to a thing that has the focus", () => {
  const node = lane();
  const person = screen.getByRole("button", { name: "Person 3" });
  act(() => person.focus());
  fireEvent.keyDown(person, { key: "ArrowRight" });
  expect(node.scrollLeft).toBe(0);
});

it("has keys at both ends of its rule and a mark for each thing", () => {
  const node = lane();
  fireEvent.click(screen.getByRole("button", { name: "Further along" }));
  expect(node.scrollLeft).toBeGreaterThan(500);
  fireEvent.click(screen.getByRole("button", { name: "Back along" }));
  expect(node.scrollLeft).toBeLessThan(200);
  expect(document.querySelectorAll('[data-mark][data-light="amber"]')).toHaveLength(10);
});

it("gives the world back when the page is left", () => {
  const node = lane();
  node.scrollLeft = 300;
  fireEvent.scroll(node);
  cleanup();
  expect($walked.get()).toBe(0);
});

it("comes along with a hand on its bare ground, and not with one on a thing", () => {
  const node = lane();
  const press = { button: 0, pointerType: "mouse", pointerId: 1 };
  fireEvent.pointerDown(screen.getByRole("heading", { name: "Your move · 10" }), {
    ...press,
    clientX: 500,
  });
  fireEvent.pointerMove(node, { ...press, clientX: 380 });
  expect(node.scrollLeft).toBe(120);
  fireEvent.pointerUp(node, press);
  fireEvent.pointerDown(screen.getByRole("button", { name: "Person 3" }), {
    ...press,
    clientX: 500,
  });
  fireEvent.pointerMove(node, { ...press, clientX: 300 });
  expect(node.scrollLeft).toBe(120);
});

it("goes a view along with Page Down and to its ends with End and Home", () => {
  const node = lane();
  act(() => node.focus());
  fireEvent.keyDown(node, { key: "PageDown" });
  expect(node.scrollLeft).toBeGreaterThan(500);
  fireEvent.keyDown(node, { key: "End" });
  expect(node.scrollLeft).toBe(1200);
  fireEvent.keyDown(node, { key: "Home" });
  expect(node.scrollLeft).toBe(0);
});

it("is pulled by the ground inside a tab's panel, and not by a thing standing on it", () => {
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(2000);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  render(
    <Walk label="Everyone">
      <div role="tabpanel" aria-label="All">
        <button type="button" data-walk-item="">
          Priya
        </button>
      </div>
    </Walk>,
  );
  const node = screen.getByRole("region", { name: "Everyone" });

  fireEvent.pointerDown(screen.getByRole("button", { name: "Priya" }), {
    button: 0,
    pointerType: "mouse",
    clientX: 500,
  });
  expect(node).not.toHaveAttribute("data-held");

  fireEvent.pointerDown(screen.getByRole("tabpanel"), {
    button: 0,
    pointerType: "mouse",
    clientX: 500,
  });
  expect(node).toHaveAttribute("data-held");
});
