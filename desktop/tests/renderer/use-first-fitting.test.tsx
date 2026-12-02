// useFirstFitting (lib/use-first-fitting.ts), the start keys' line: the first text that fits two
// lines of the line's width, read again when the window's fonts arrive; the first with no layout.
import { act, render } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, expect, it, onTestFinished, vi } from "vitest";
import { useFirstFitting } from "../../src/renderer/lib/use-first-fitting";

const TEXTS = ["a long line of many words", "a shorter line", "short"];

/** A line 100 px wide with 16 px lines, whose unseen copies are as tall as their text needs at
 * `perLine` characters to a line. */
function layout(perLine: () => number) {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const lines = Math.ceil((this.textContent ?? "").length / perLine());
    const height = this.dataset.line !== undefined ? 32 : lines * 16;
    return { width: 100, height, top: 0, left: 0, right: 100, bottom: height } as DOMRect;
  });
  vi.spyOn(window, "getComputedStyle").mockReturnValue({
    lineHeight: "16px",
  } as CSSStyleDeclaration);
}

function Line({ shown }: { shown: (at: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const line = useRef<HTMLSpanElement>(null);
  shown(useFirstFitting(TEXTS, box, line, 2));
  return (
    <div ref={box}>
      <span ref={line} data-line="" />
    </div>
  );
}

afterEach(() => void vi.restoreAllMocks());

it("with no layout, gives the first", () => {
  const seen: number[] = [];
  render(<Line shown={(at) => seen.push(at)} />);
  expect(seen.at(-1)).toBe(0);
});

it("gives the first text that fits two lines, -1 when none does", () => {
  layout(() => 8);
  const seen: number[] = [];
  render(<Line shown={(at) => seen.push(at)} />);
  // 25 characters need 4 lines at 8 a line, 14 need 2.
  expect(seen.at(-1)).toBe(1);
  vi.restoreAllMocks();
  layout(() => 1);
  const none: number[] = [];
  render(<Line shown={(at) => none.push(at)} />);
  expect(none.at(-1)).toBe(-1);
});

it("measures again when the window's fonts arrive", () => {
  let perLine = 8;
  layout(() => perLine);
  const fonts = new EventTarget();
  Object.defineProperty(fonts, "ready", { value: new Promise(() => {}) });
  Object.defineProperty(document, "fonts", { configurable: true, value: fonts });
  onTestFinished(() => void Reflect.deleteProperty(document, "fonts"));
  const seen: number[] = [];
  render(<Line shown={(at) => seen.push(at)} />);
  expect(seen.at(-1)).toBe(1);
  perLine = 13;
  act(() => void fonts.dispatchEvent(new Event("loadingdone")));
  expect(seen.at(-1)).toBe(0);
});
