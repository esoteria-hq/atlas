// The orb while Atlas is behind another app (Akash, 2026-10-14): an idle orb settles, its light
// easing to rest over about 300 ms, then asks for no more frames; focus moves it again at once; a
// state doing something (working) keeps moving. And the capsule's answer follows Reduce Motion live.
import { act, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useReveal } from "../../src/renderer/app/capsule/reveal";
import { Orb } from "../../src/renderer/components/orb/Orb";

const realGetContext = HTMLCanvasElement.prototype.getContext;
let painted = 0;

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance", "setTimeout"],
  });
  painted = 0;
  // A 2D context that only counts frames: the real engine draws on it.
  HTMLCanvasElement.prototype.getContext = (() => ({
    clearRect: () => painted++,
    beginPath: () => undefined,
    arc: () => undefined,
    fill: () => undefined,
    fillStyle: "",
  })) as unknown as typeof realGetContext;
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
});

afterEach(() => {
  HTMLCanvasElement.prototype.getContext = realGetContext;
  vi.restoreAllMocks();
});

const frames = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const paintsOver = (ms: number) => {
  const before = painted;
  frames(ms);
  return painted - before;
};
const blur = () => act(() => void window.dispatchEvent(new Event("blur")));
const focus = () => act(() => void window.dispatchEvent(new Event("focus")));

describe("the orb while Atlas is behind another app", () => {
  it("settles when the window loses focus, then stops; focus moves it again at once", () => {
    render(<Orb size={72} state="idle" />);
    expect(paintsOver(500)).toBeGreaterThan(20);

    blur();
    expect(paintsOver(250)).toBeGreaterThan(10); // easing to rest, not cut
    frames(200);
    expect(paintsOver(1000)).toBe(0);
    expect(vi.getTimerCount()).toBe(0); // no animation frame waiting

    focus();
    expect(paintsOver(100)).toBeGreaterThan(4);
  });

  it("keeps moving while it is doing something, and settles when it goes idle", () => {
    const { rerender } = render(<Orb size={30} state="working" />);
    blur();
    frames(600);
    expect(paintsOver(1000)).toBeGreaterThan(50);

    rerender(<Orb size={30} state="idle" />);
    frames(1200); // the state's 0.7 s blend finishes, the light settles
    expect(paintsOver(1000)).toBe(0);
  });

  it("stops at once when the window is hidden", () => {
    render(<Orb size={30} state="working" />);
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(paintsOver(500)).toBe(0);
  });
});

describe("the capsule's answer under Reduce Motion, followed live", () => {
  it("lands whole the moment Reduce Motion is turned on mid-answer", () => {
    vi.useFakeTimers();
    let reduce = false;
    const heard = new Set<() => void>();
    vi.stubGlobal("matchMedia", () => ({
      get matches() {
        return reduce;
      },
      addEventListener: (_: string, listener: () => void) => heard.add(listener),
      removeEventListener: (_: string, listener: () => void) => heard.delete(listener),
    }));
    const text = "One two three four five six seven eight";
    const { result } = renderHook(() => useReveal(text));
    expect(result.current).toBe("One");

    reduce = true;
    act(() => heard.forEach((listener) => listener()));

    expect(result.current).toBe(text);
  });
});
