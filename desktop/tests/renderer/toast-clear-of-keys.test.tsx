// A toast takes the lowest place that covers no key of the page; a card that opens is no key.
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { toast, ToastHost } from "../../src/renderer/components/toast";

const HEIGHT = 900;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function pageWith(boxes: Record<string, readonly [top: number, bottom: number]>, height = HEIGHT) {
  vi.spyOn(window, "innerHeight", "get").mockReturnValue(height);
  vi.spyOn(window, "innerWidth", "get").mockReturnValue(1440);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const [top, bottom] = boxes[this.textContent ?? ""] ?? [0, 0];
    const width = bottom > top ? 200 : 0;
    return { top, bottom, left: 1150, right: 1350, width, height: bottom - top } as DOMRect;
  });
  render(
    <>
      <main>
        {Object.keys(boxes).map((name) => (
          <button key={name}>{name}</button>
        ))}
      </main>
      <ToastHost />
    </>,
  );
  act(() => void toast("Set aside."));
  const host = screen.getByRole("status").parentElement;
  return Number.parseFloat(host?.style.bottom ?? "");
}

it("stands at the foot of a page with no key there", () => {
  expect(pageWith({ Send: [300, 336] })).toBe(12);
});

it("stands over the rule's names, on the card above them", () => {
  const bottom = pageWith({ "Further along": [860, 880], "A whole card": [300, 840] });
  expect(HEIGHT - bottom).toBeLessThanOrEqual(860);
});

it("lies over a lane's arrow in a short window rather than in the middle of the page", () => {
  const keys = {
    "Further along": [560, 590],
    "Take over": [480, 516],
    "Not now": [430, 466],
  } as const;
  expect(pageWith({ ...keys, Details: [380, 416] }, 620)).toBe(12);
});

it("goes on past a card's own keys to the first gap that holds it", () => {
  const bottom = pageWith({ "Further along": [860, 880], Send: [800, 836] });
  expect(HEIGHT - bottom).toBeLessThanOrEqual(800);
});
