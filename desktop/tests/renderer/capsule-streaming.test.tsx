// Renderer tests for live streaming Compose answers in the capsule sheet.
import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { orbStateFor, spokenFor } from "../../src/renderer/app/capsule/Capsule";
import { article, openCapsule } from "./capsule-harness";

type AnswerViewShape = Extract<CapsuleView, { kind: "answer" }>;

function streamingView(text: string, extra: Partial<AnswerViewShape> = {}): AnswerViewShape {
  return {
    kind: "answer",
    text,
    insertable: false,
    line: null,
    streaming: true,
    sheetWidest: 480,
    sheetTallest: 560,
    ...extra,
  };
}

function instantView(text: string, extra: Partial<AnswerViewShape> = {}): AnswerViewShape {
  return {
    kind: "answer",
    text,
    insertable: true,
    app: "Mail",
    line: null,
    instant: true,
    sheetWidest: 480,
    sheetTallest: 560,
    ...extra,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("streaming answer in the capsule renderer", () => {
  it("shows streamed text immediately with working orb, silent status, and streaming chrome", async () => {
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
    const first = streamingView("One two three four", {
      insertable: true,
      closesAt: Date.now() + 5_000,
    });
    capsule.view(first);

    await act(async () => {
      vi.advanceTimersByTime(40);
    });

    expect(article()).toHaveTextContent("One two three four");
    expect(orbStateFor(first)).toBe("working");
    expect(document.querySelector(".capsule-orb")).toHaveAttribute("data-state", "working");
    expect(spokenFor(first)).toBe("");
    expect(screen.getByRole("status").textContent).toBe("");
    expect(document.querySelector(".sheet")).toHaveAttribute("data-writing");
    expect(document.querySelector(".sheet-dismiss")).toHaveTextContent(/^Escto dismiss$/);
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull();
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
    expect(document.querySelector(".sheet-context")).toBeNull();
    expect(document.querySelector(".time-left")).toBeNull();
    expect(document.querySelector<HTMLElement>(".sheet")?.style.width).toBe("");
    expect(mirrorReads).toBe(0);
    expect(capsule.sent()).not.toContainEqual({ kind: "painted", view: "answer" });
  });

  it("keeps one mounted sheet across deltas and finishes instantly without useReveal replay", async () => {
    vi.useFakeTimers();
    const own = HTMLElement.prototype.getBoundingClientRect;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
      this: HTMLElement,
    ) {
      if (this.classList.contains("sheet-mirror"))
        return DOMRect.fromRect({ width: 320, height: 22 });
      return own.call(this);
    });

    const capsule = openCapsule();
    capsule.view(streamingView("Thursday "));
    const sheetEl = document.querySelector<HTMLElement>(".sheet");
    expect(sheetEl).not.toBeNull();

    capsule.view(streamingView("Thursday works for me."));
    expect(document.querySelector(".sheet")).toBe(sheetEl);
    expect(article()).toHaveTextContent("Thursday works for me.");

    const final = instantView("Thursday works for me.");
    capsule.view(final);

    expect(document.querySelector(".sheet")).toBe(sheetEl);
    expect(article()).toHaveTextContent("Thursday works for me.");
    expect(orbStateFor(final)).toBe("idle");
    expect(document.querySelector(".capsule-orb")).toHaveAttribute("data-state", "idle");
    expect(screen.getByRole("status").textContent).toBe("Answer ready");
    expect(document.querySelector(".sheet")).not.toHaveAttribute("data-writing");
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Insert in Mail/ })).toBeTruthy();
    expect(sheetEl?.style.width).toBe("357px");

    await act(async () => {
      vi.advanceTimersByTime(40);
    });
    expect(capsule.sent()).toContainEqual({ kind: "painted", view: "answer" });
  });
});
