// Hidden-window visibility pausing (TanStack focusManager + Orb rAF) and virtualized lists/grids.
import { focusManager } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EngineClient } from "../../src/shared/engine-client";
import { Orb } from "../../src/renderer/components/orb/Orb";
import { createReach } from "../../src/renderer/store/reach";
import { $windowShown, setWindowShown } from "../../src/renderer/store/window-visibility";
import { FakeWindowShown } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

const realGetContext = HTMLCanvasElement.prototype.getContext;

afterEach(() => {
  cleanup();
  setWindowShown(true);
  focusManager.setFocused(undefined);
  HTMLCanvasElement.prototype.getContext = realGetContext;
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("hidden-window visibility pauses pollers and Orb animation", () => {
  it("updates $windowShown, pauses focusManager and Orb on onShown(false), and restores all on onShown(true)", () => {
    vi.useFakeTimers({
      toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance", "setTimeout"],
    });
    let painted = 0;
    HTMLCanvasElement.prototype.getContext = (() => ({
      clearRect: () => painted++,
      beginPath: () => undefined,
      moveTo: () => undefined,
      arc: () => undefined,
      fill: () => undefined,
      set fillStyle(_value: string) {
        return;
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

    const shown = new FakeWindowShown();
    const engine = {
      state: "open",
      pressHeld: false,
      onState: () => () => undefined,
      onPressHeld: () => () => undefined,
      reachable: () => undefined,
    } as unknown as EngineClient;
    const reach = createReach(engine, {
      isShown: async () => shown.shown,
      onShown: (listener) => shown.onShown(listener),
      now: async () => "open",
      onChange: () => () => undefined,
      report: () => undefined,
      check: async () => "signed-in",
    });
    const stopReach = reach.$reach.subscribe(() => undefined);

    const paintsOver = (ms: number) => {
      const before = painted;
      act(() => vi.advanceTimersByTime(ms));
      return painted - before;
    };

    render(<Orb size={30} state="working" />);
    expect($windowShown.get()).toBe(true);
    expect(focusManager.isFocused()).toBe(true);
    // 30 a second at rest.
    expect(paintsOver(500)).toBeGreaterThan(12);

    act(() => shown.show(false));
    expect($windowShown.get()).toBe(false);
    expect(focusManager.isFocused()).toBe(false);
    expect(paintsOver(500)).toBe(0);

    act(() => shown.show(true));
    expect($windowShown.get()).toBe(true);
    expect(focusManager.isFocused()).toBe(true);
    // 30 a second at rest.
    expect(paintsOver(500)).toBeGreaterThan(12);

    act(() => shown.show(false));
    expect($windowShown.get()).toBe(false);
    expect(focusManager.isFocused()).toBe(false);

    stopReach();
    act(() => vi.advanceTimersByTime(1_000));
    expect($windowShown.get()).toBe(true);
    expect(focusManager.isFocused()).toBe(true);
  });
});

describe("SheetGrid row virtualization", () => {});

describe("RolodexPage with many people", () => {
  it("draws a screen of 50 at a time, however many there are", async () => {
    const engine = new FakeEngine();
    for (let i = 1; i <= 120; i++) {
      const name = `Contact ${String(i).padStart(3, "0")}`;
      engine.rolodexPages.add(
        pageOf(
          entryOf({
            path: `people/contact-${i}.md`,
            name,
            relationship: "client",
            tab: "clients",
          }),
        ),
      );
    }

    const { user } = await openMainWindow({ engine });
    await railTo(user, "People");
    await screen.findByRole("heading", { level: 1, name: "People" });
    await screen.findByRole("button", { name: /Contact 001/ });

    const drawn = () => screen.getAllByRole("button", { name: /Contact \d{3}/ }).length;
    expect(drawn()).toBe(50);
    expect(screen.queryByRole("button", { name: /Contact 095/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show more" }));

    expect(await screen.findByRole("button", { name: /Contact 095/ })).toBeInTheDocument();
    expect(drawn()).toBe(100);
  });
});
