// Regression tests for renderer capsule reveal, reading cleanup, sheet width, and height guards.
import { act, fireEvent } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ROOM_PX } from "../../src/renderer/app/capsule/Capsule";
import { revealedAt } from "../../src/renderer/app/capsule/reveal";
import { ANSWER_WORD_MS, revealMs } from "../../src/shared/capsule-pace";
import { answer, drafted, openCapsule } from "./capsule-harness";

function wordsWithTrailingFence(count: number): string {
  const words = Array.from({ length: count }, (_, i) => `word${i + 1}`).join(" ");
  return `\`\`\`\n${words}\n\`\`\``;
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  Object.defineProperty(window, "innerHeight", { configurable: true, value: 768 });
});

describe("Bug 3 (renderer): useReading() clears held reading state on unmount", () => {
  it("sends reading held=false when a hovered answer sheet unmounts for a follow-up", () => {
    const capsule = openCapsule();
    capsule.view(answer("First answer."));
    const sheet = document.querySelector<HTMLElement>(".sheet");
    if (!sheet) throw new Error("expected sheet");

    fireEvent.pointerEnter(sheet);
    capsule.view({ kind: "working", going: true, line: null });

    const readings = capsule.sent().filter((action) => action.kind === "reading");
    expect(readings).toEqual([
      { kind: "reading", held: true },
      { kind: "reading", held: false },
    ]);
  });
});

describe("Bug 6: revealedAt() and useReveal() finish cleanly without cutting trailing tokens", () => {
  it.each([51, 57, 73])(
    "keeps trailing non-word tokens at revealMs(text) for %d-word answers",
    (count) => {
      const text = wordsWithTrailingFence(count);
      expect(revealedAt(text, revealMs(text))).toBe(text);
    },
  );

  it("clears data-writing and fires painted(answer) even with leading or trailing whitespace", async () => {
    vi.useFakeTimers();
    const capsule = openCapsule();
    const padded = "  Hello world.  ";
    capsule.view(answer(padded));

    await act(async () => {
      vi.advanceTimersByTime(revealMs(padded) + ANSWER_WORD_MS * 4);
    });
    await act(async () => {
      vi.advanceTimersByTime(32);
    });
    const sheet = document.querySelector<HTMLElement>(".sheet");
    expect(sheet?.hasAttribute("data-writing")).toBe(false);
    expect(capsule.sent()).toContainEqual({ kind: "painted", view: "answer" });
  });
});

describe("Bug 7: useSheetWidth reflow avoidance, card-only width, and AnswerView card key", () => {
  it("clears inline width for card-only answers and measures mirror once across reveal ticks", async () => {
    vi.useFakeTimers();
    const own = HTMLElement.prototype.getBoundingClientRect;
    let mirrorReads = 0;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (this.classList.contains("sheet-mirror")) {
        mirrorReads += 1;
        return DOMRect.fromRect({ width: 220, height: 22 });
      }
      return own.call(this);
    });

    const capsule = openCapsule();
    const cardView = drafted();
    if (cardView.kind !== "answer") throw new Error("expected answer");
    capsule.view({ ...cardView, sheetWidest: 480 });
    expect(document.querySelector<HTMLElement>(".sheet")?.style.width).toBe("");
    expect(mirrorReads).toBe(0);

    capsule.view(answer("One two three four five six seven eight nine ten."));
    expect(mirrorReads).toBe(1);
    for (let tick = 0; tick < 5; tick += 1) {
      await act(async () => {
        vi.advanceTimersByTime(ANSWER_WORD_MS);
      });
    }
    expect(mirrorReads).toBe(1);
  });

  it("remounts AnswerView when switching between two card-only answers with empty text", () => {
    const capsule = openCapsule();
    capsule.view(drafted({ id: "card-1", summary: "First invite" }));
    const firstSheet = document.querySelector<HTMLElement>(".sheet");

    capsule.view(drafted({ id: "card-2", summary: "Second invite" }));
    const secondSheet = document.querySelector<HTMLElement>(".sheet");

    expect(firstSheet).not.toBeNull();
    expect(secondSheet).not.toBeNull();
    expect(secondSheet).not.toBe(firstSheet);
  });
});

describe("Bug 8: useReportedHeight waits for full ROOM_PX before unhiding the sheet", () => {
  it("keeps the sheet hidden while top padding is still clipped and reveals once ROOM_PX fits", () => {
    const own = HTMLElement.prototype.getBoundingClientRect;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (!this.classList.contains("capsule-stack")) return own.call(this);
      return DOMRect.fromRect({ x: 0, y: 0, width: 480, height: 168 });
    });

    Object.defineProperty(window, "innerHeight", { configurable: true, value: 168 + 38 });
    const capsule = openCapsule();
    capsule.view(answer("Thursday works."));

    expect(document.querySelector<HTMLElement>(".sheet")).not.toBeVisible();

    Object.defineProperty(window, "innerHeight", { configurable: true, value: 168 + ROOM_PX });
    act(() => {
      window.dispatchEvent(new Event("resize"));
    });
    expect(document.querySelector<HTMLElement>(".sheet")).toBeVisible();
  });
});
