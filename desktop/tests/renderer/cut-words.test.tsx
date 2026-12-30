// A title with room for a line or two ends after a whole word, and says the whole of it on hover.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CutWords } from "../../src/renderer/components/cut-words";

const LINE = 20;
/** Twenty letters to a line, as a browser would lay them out. */
const linesOf = (node: Element) => Math.max(1, Math.ceil((node.textContent ?? "").length / LINE));

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(200);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(2 * LINE);
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return linesOf(this) * LINE;
  });
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (
    this: HTMLElement,
  ) {
    return linesOf(this) * LINE;
  });
  // The place of its last letter: ten wide, and where the browser would have put it.
  Range.prototype.getBoundingClientRect = function (this: Range) {
    const last = this.endOffset - 1;
    return new DOMRect((last % LINE) * 10, Math.floor(last / LINE) * LINE, 9, LINE);
  };
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("cuts a long title after a whole word and keeps the whole in its title", () => {
  const whole = "Contractual responsibilities, subprocessors and recertification";
  render(<CutWords>{whole}</CutWords>);
  expect(screen.getByTitle(whole)).toHaveTextContent(/^Contractual responsibilities…$/);
});

it("leaves a title that fits as it is, with nothing to hover for", () => {
  render(<CutWords>Pilot terms for Acme</CutWords>);
  expect(screen.getByText("Pilot terms for Acme")).not.toHaveAttribute("title");
});

it("writes nothing to the page to find where to cut", () => {
  const written = vi.spyOn(Element.prototype, "after");
  render(<CutWords>{"one more word ".repeat(40).trim()}</CutWords>);
  expect(screen.getByText(/…$/)).toBeInTheDocument();
  expect(written).not.toHaveBeenCalled();
});

it("finds it again from the whole title when its box changes", () => {
  const whole = "Contractual responsibilities, subprocessors and recertification";
  const { rerender } = render(<CutWords>{whole}</CutWords>);
  rerender(<CutWords lines={1}>{whole}</CutWords>);
  expect(screen.getByTitle(whole)).toHaveTextContent(/^Contractual…$/);
});
