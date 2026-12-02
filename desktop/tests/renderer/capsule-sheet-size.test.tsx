// The sheet over the capsule comes up whole: drawn only once its window holds it, the height it
// asks for its own, whatever the window's height now. jsdom has no layout, so the stack's height
// is laid out here as a browser would lay it out from its content.
import { act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { ANSWER_WORD_MS, REVEAL_MOST_MS } from "../../src/shared/capsule-pace";
import { openCapsule } from "./capsule-harness";

/** The window's light over the stack and shadow under it (capsule.css's `#root` padding). */
const ROOM_PX = 40 + 38;

/** The stack lays out `px` tall, the height its content takes. */
function stackLaysOut(px: () => number) {
  const own = HTMLElement.prototype.getBoundingClientRect;
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    if (!this.classList.contains("capsule-stack")) return own.call(this);
    return DOMRect.fromRect({ x: 0, y: 0, width: 480, height: px() });
  });
}

/** Main sized the window `px` tall, as it does to a height report. */
function windowIs(px: number) {
  Object.defineProperty(window, "innerHeight", { configurable: true, value: px });
  act(() => {
    window.dispatchEvent(new Event("resize"));
  });
}

const reply: CapsuleView = {
  kind: "answer",
  text: "Hi Priya,\n\nCan we move the pilot to Thursday?",
  insertable: false,
  line: null,
  askMore: true,
  sheetWidest: 480,
  sheetTallest: 560,
};

const sheet = () => document.querySelector<HTMLElement>(".sheet");

afterEach(() => {
  vi.restoreAllMocks();
  Object.defineProperty(window, "innerHeight", { configurable: true, value: 768 });
});

describe("a sheet replacing the working bar", () => {
  it("shows only once main has grown the window to hold it", () => {
    const stack = { px: 36 };
    stackLaysOut(() => stack.px);
    windowIs(36 + ROOM_PX);
    const capsule = openCapsule();
    capsule.view({ kind: "working", going: true, line: "Writing the email" });

    stack.px = 168;
    capsule.view(reply);
    const asked = capsule.sent().flatMap((each) => (each.kind === "height" ? [each.height] : []));

    expect(sheet()).not.toBeVisible();
    windowIs(asked.at(-1) ?? 0);
    expect(sheet()).toBeVisible();
  });

  it("stays drawn as a card grows it past its window, never blinking out", () => {
    const stack = { px: 168 };
    stackLaysOut(() => stack.px);
    windowIs(168 + ROOM_PX);
    const capsule = openCapsule();
    capsule.view(reply);

    stack.px = 300;
    capsule.view({ ...reply, line: "Waiting in Needs you" });

    expect(sheet()).toBeVisible();
  });

  it("draws the held answer under a follow-up at once when the window already holds it", () => {
    const stack = { px: 168 };
    stackLaysOut(() => stack.px);
    windowIs(168 + ROOM_PX);
    const capsule = openCapsule();
    capsule.view(reply);

    stack.px = 140;
    capsule.view({ kind: "listening", under: reply.text, sheetTallest: 560 });

    expect(sheet()).toBeVisible();
    expect(sheet()).toHaveAttribute("data-held");
  });
});

describe("an answer being written", () => {
  it("asks for the room its sheet may still grow into, so no line it gets is cut", async () => {
    vi.useFakeTimers();
    stackLaysOut(() => 168);
    const capsule = openCapsule();
    const heights = () =>
      capsule.sent().flatMap((each) => (each.kind === "height" ? [each.height] : []));

    capsule.view(reply);
    const writing = heights().at(-1);
    await act(async () => vi.advanceTimersByTime(REVEAL_MOST_MS + ANSWER_WORD_MS));

    // jsdom lays the sheet out 0px tall, so all of its 560px cap is still to grow into.
    expect(writing).toBe(168 + 560 + ROOM_PX);
    expect(heights().at(-1)).toBe(168 + ROOM_PX);
  });
});

describe("an answer's width", () => {
  it("is its whole answer's from the first word, so the sheet never grows sideways", () => {
    const own = HTMLElement.prototype.getBoundingClientRect;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (!this.classList.contains("sheet-mirror")) return own.call(this);
      const rows = (this.dataset["line"] ?? "").split("\n").map((row) => row.length);
      return DOMRect.fromRect({ width: Math.max(...rows) * 8, height: 22 });
    });
    const capsule = openCapsule();

    capsule.view({
      ...reply,
      text: "Hi Priya,\n\nCan we move the pilot to Thursday? Let me know what time works for you.",
    });

    expect(sheet()?.style.width).toBe("480px");
  });
});
