// The orb while Atlas is behind another app.
import { act, cleanup, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useReveal } from "../../src/renderer/app/capsule/reveal";
import { Orb } from "../../src/renderer/components/orb/Orb";
import { setTheme } from "../../src/renderer/store/theme";

const realGetContext = HTMLCanvasElement.prototype.getContext;
let painted = 0;
let lastFill = "";

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance", "setTimeout"],
  });
  painted = 0;
  lastFill = "";
  setTheme("light");
  HTMLCanvasElement.prototype.getContext = (() => ({
    clearRect: () => painted++,
    beginPath: () => undefined,
    arc: () => undefined,
    fill: () => undefined,
    set fillStyle(value: string) {
      lastFill = value;
    },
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
  cleanup();
  HTMLCanvasElement.prototype.getContext = realGetContext;
  setTheme("system");
  localStorage.removeItem("atlas.appearance.theme");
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
    expect(paintsOver(250)).toBeGreaterThan(10);
    frames(200);
    expect(paintsOver(1000)).toBe(0);
    expect(vi.getTimerCount()).toBe(0);

    focus();
    expect(paintsOver(100)).toBeGreaterThan(4);
  });

  it("keeps moving while it is doing something, and settles when it goes idle", () => {
    const { rerender } = render(<Orb size={30} state="working" />);
    blur();
    frames(600);
    expect(paintsOver(1000)).toBeGreaterThan(50);

    rerender(<Orb size={30} state="idle" />);
    frames(1200);
    expect(paintsOver(1000)).toBe(0);
  });

  it("stops at once when the window is hidden", () => {
    render(<Orb size={30} state="working" />);
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(paintsOver(500)).toBe(0);
  });

  it("uses the light ink dot palette in dark mode and switches live with theme", () => {
    render(<Orb size={72} state="idle" />);
    frames(100);
    expect(lastFill).toContain("rgba(18,17,23,");

    act(() => setTheme("dark"));
    frames(100);
    expect(lastFill).toContain("rgba(237,235,240,");

    act(() => setTheme("obsidian"));
    frames(100);
    expect(lastFill).toContain("rgba(237,235,240,");

    act(() => setTheme("light"));
    frames(100);
    expect(lastFill).toContain("rgba(18,17,23,");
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
