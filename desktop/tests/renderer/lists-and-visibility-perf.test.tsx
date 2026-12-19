// Hidden-window visibility pausing (TanStack focusManager + Orb rAF) and virtualized lists/grids.
import { focusManager } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EngineClient } from "../../src/shared/engine-client";
import { SheetGrid } from "../../src/renderer/app/files/SheetGrid";
import { Orb } from "../../src/renderer/components/orb/Orb";
import { createReach } from "../../src/renderer/store/reach";
import { $windowShown, setWindowShown } from "../../src/renderer/store/window-visibility";
import { FakeWindowShown } from "./fake-bridge";
import { FakeEngine } from "./fake-engine";
import { drawnRows, fakeLayout, scrollPageTo } from "./fake-layout";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";

const realGetContext = HTMLCanvasElement.prototype.getContext;

function must<T>(value: T | null | undefined, label: string): T {
  if (value == null) throw new Error(`Expected ${label}`);
  return value;
}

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
    expect(paintsOver(500)).toBeGreaterThan(20);

    act(() => shown.show(false));
    expect($windowShown.get()).toBe(false);
    expect(focusManager.isFocused()).toBe(false);
    expect(paintsOver(500)).toBe(0);

    act(() => shown.show(true));
    expect($windowShown.get()).toBe(true);
    expect(focusManager.isFocused()).toBe(true);
    expect(paintsOver(500)).toBeGreaterThan(20);

    act(() => shown.show(false));
    expect($windowShown.get()).toBe(false);
    expect(focusManager.isFocused()).toBe(false);

    stopReach();
    act(() => vi.advanceTimersByTime(1_000));
    expect($windowShown.get()).toBe(true);
    expect(focusManager.isFocused()).toBe(true);
  });
});

describe("SheetGrid row virtualization", () => {
  it("mounts only the visible viewport window for 2,000 rows while preserving selection", () => {
    const sheet = {
      name: "Transactions",
      rows: Array.from({ length: 2_000 }, (_, i) => [`Item ${i + 1}`, String((i + 1) * 10)]),
      truncated: false,
    };

    render(<SheetGrid sheets={[sheet]} />);

    const table = screen.getByRole("table", { name: "Transactions" });
    const mounted = table.querySelectorAll("tbody tr[data-row]");
    expect(mounted.length).toBeGreaterThan(10);
    expect(mounted.length).toBeLessThan(80);
    expect(table.querySelectorAll("tbody tr").length).toBeLessThan(85);

    const cell = must(
      table.querySelector<HTMLTableCellElement>('td[data-row="2"][data-col="1"]'),
      "cell B3",
    );
    fireEvent.mouseDown(cell, { button: 0 });
    fireEvent.mouseUp(window);

    const bar = screen.getByRole("status", { name: "Selection summary" });
    expect(within(bar).getByText("B3")).toBeInTheDocument();
    expect(within(bar).getByText("Sum 30")).toBeInTheDocument();

    const grid = must(table.parentElement, "grid container");
    Object.defineProperty(grid, "clientHeight", { configurable: true, value: 600 });
    Object.defineProperty(grid, "scrollTop", {
      configurable: true,
      value: 1_500 * 28,
      writable: true,
    });
    fireEvent.scroll(grid);

    const afterScroll = table.querySelectorAll("tbody tr[data-row]");
    expect(afterScroll.length).toBeLessThan(80);
    const deepCell = must(
      table.querySelector<HTMLTableCellElement>('td[data-row="1500"][data-col="1"]'),
      "cell B1501",
    );
    fireEvent.mouseDown(deepCell, { button: 0 });
    fireEvent.mouseUp(window);

    expect(within(bar).getByText("B1501")).toBeInTheDocument();
    expect(within(bar).getByText("Sum 15,010")).toBeInTheDocument();
  });
});

describe("RolodexPage virtualization", () => {
  it("renders only the visible window when more than 60 people are loaded", async () => {
    fakeLayout();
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
    await railTo(user, "Rolodex");
    await screen.findByRole("heading", { level: 1, name: "Rolodex" });
    await screen.findByRole("button", { name: /Contact 001/ });

    await user.click(screen.getByRole("button", { name: "Show more" }));

    await waitFor(() => expect(drawnRows()).toBeGreaterThan(5));
    expect(drawnRows()).toBeLessThan(40);
    expect(screen.queryByRole("button", { name: /Contact 095/ })).not.toBeInTheDocument();

    await scrollPageTo(95 * 56);

    expect(await screen.findByRole("button", { name: /Contact 095/ })).toBeInTheDocument();
    expect(drawnRows()).toBeLessThan(40);
  });
});
