// Resizing the left sidebar: width bounds, drag, keyboard adjustment, reset, and persistence.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import type { AtlasBridge } from "../../src/preload/bridge";
import {
  clampRailWidth,
  maxRailWidth,
  RAIL_MAIN_MIN,
  RAIL_MAX_WIDTH,
  RAIL_MIN_WIDTH,
  RAIL_WIDTH,
} from "../../src/renderer/store/rail-fold";
import { forgetOnSignOut } from "../../src/renderer/store/sign-out";
import { createUnsent } from "../../src/renderer/store/unsent";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const divider = () => screen.getByRole("separator", { name: "Resize the sidebar" });
const shellGrid = () => rail().closest<HTMLElement>("[style*='--rail-width']");

function setViewportWidth(px: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: px });
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.split(" and ").every((part) => {
      const [, kind, value] = /\((min|max)-width:\s*(\d+)px\)/.exec(part) ?? [];
      return kind === "min" ? px >= Number(value) : kind === "max" ? px <= Number(value) : false;
    }),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

afterEach(() => {
  localStorage.clear();
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 1024 });
  vi.unstubAllGlobals();
});

describe("rail width bounds", () => {
  it("clamps requested widths between the minimum floor and the viewport-aware maximum", () => {
    expect(RAIL_MIN_WIDTH).toBe(180);
    expect(RAIL_WIDTH).toBe(232);
    expect(RAIL_MAX_WIDTH).toBe(420);
    expect(RAIL_MAIN_MIN).toBe(480);

    expect(maxRailWidth(1440)).toBe(420);
    expect(maxRailWidth(840)).toBe(360);
    expect(maxRailWidth(600)).toBe(180);

    expect(clampRailWidth(120, 1440)).toBe(180);
    expect(clampRailWidth(315.6, 1440)).toBe(316);
    expect(clampRailWidth(600, 1440)).toBe(420);
    expect(clampRailWidth(400, 840)).toBe(360);
  });

  it("keeps the saved rail width across sign out", async () => {
    const previous = window.atlas as AtlasBridge | undefined;
    onTestFinished(() => {
      window.atlas = previous as AtlasBridge;
      createUnsent();
    });
    localStorage.setItem("atlas.rail.width", "310");
    const forget = vi.fn(async () => {
      localStorage.clear();
      return [];
    });
    window.atlas = { ...previous, signIn: { ...previous?.signIn, forget } } as AtlasBridge;

    await forgetOnSignOut();

    expect(localStorage.getItem("atlas.rail.width")).toBe("310");
  });
});

describe("left sidebar drag resize", () => {
  it("widens and shrinks the rail by dragging within clamped bounds and persists the width", async () => {
    setViewportWidth(1440);
    await openMainWindow({ engine: new FakeEngine() });

    const handle = divider();
    expect(handle).toHaveClass("no-drag");
    expect(handle).toHaveAttribute("aria-valuemin", "180");
    expect(handle).toHaveAttribute("aria-valuemax", "420");
    expect(handle).toHaveAttribute("aria-valuenow", "232");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("232px");

    fireEvent.pointerDown(handle, { clientX: 232, button: 0, pointerId: 1 });
    expect(handle).toHaveAttribute("data-dragging");
    fireEvent.pointerMove(handle, { clientX: 332, pointerId: 1 });
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("332px");
    expect(handle).toHaveAttribute("aria-valuenow", "332");
    expect(localStorage.getItem("atlas.rail.width")).toBe("332");

    fireEvent.pointerMove(handle, { clientX: 900, pointerId: 1 });
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("420px");
    expect(handle).toHaveAttribute("aria-valuenow", "420");

    fireEvent.pointerMove(handle, { clientX: 40, pointerId: 1 });
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("180px");
    expect(handle).toHaveAttribute("aria-valuenow", "180");

    fireEvent.pointerMove(handle, { clientX: 290, pointerId: 1 });
    fireEvent.pointerUp(handle, { clientX: 290, pointerId: 1 });
    expect(handle).not.toHaveAttribute("data-dragging");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("290px");
    expect(localStorage.getItem("atlas.rail.width")).toBe("290");
  });

  it("resets to the default width on double-click and Home, and steps with arrow keys", async () => {
    setViewportWidth(1440);
    const { user } = await openMainWindow({ engine: new FakeEngine() });

    const handle = divider();
    handle.focus();
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("280px");
    expect(localStorage.getItem("atlas.rail.width")).toBe("280");

    await user.keyboard("{ArrowLeft}");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("256px");

    await user.keyboard("{Home}");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("232px");
    expect(localStorage.getItem("atlas.rail.width")).toBeNull();

    await user.keyboard("{ArrowRight}");
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("256px");

    await user.dblClick(handle);
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("232px");
    expect(localStorage.getItem("atlas.rail.width")).toBeNull();
  });

  it("restores saved width on launch and re-clamps when the window shrinks without losing the saved preference", async () => {
    setViewportWidth(1440);
    localStorage.setItem("atlas.rail.width", "400");
    await openMainWindow({ engine: new FakeEngine() });

    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("400px");

    setViewportWidth(840);
    fireEvent(window, new Event("resize"));
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("360px");
    expect(divider()).toHaveAttribute("aria-valuemax", "360");
    expect(localStorage.getItem("atlas.rail.width")).toBe("400");

    setViewportWidth(1440);
    fireEvent(window, new Event("resize"));
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("400px");
  });

  it("hides the divider while collapsed and peeks at the resized width", async () => {
    setViewportWidth(1440);
    localStorage.setItem("atlas.rail.width", "310");
    const { user } = await openMainWindow({ engine: new FakeEngine() });

    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("310px");
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));

    expect(screen.queryByRole("separator", { name: "Resize the sidebar" })).toBeNull();
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("64px");

    fireEvent.pointerLeave(rail(), { pointerType: "mouse" });
    fireEvent.pointerEnter(rail(), { pointerType: "mouse" });
    await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
    expect(rail()).toHaveStyle({ width: "310px" });
  });

  it("hides the divider in the narrow menu drawer", async () => {
    setViewportWidth(600);
    await openMainWindow({ engine: new FakeEngine() });

    expect(screen.queryByRole("separator", { name: "Resize the sidebar" })).toBeNull();
  });

  it("falls back to the default width when stored width is corrupt and allows dragging afterward", async () => {
    setViewportWidth(1440);
    localStorage.setItem("atlas.rail.width", "not-a-number");
    await openMainWindow({ engine: new FakeEngine() });

    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("232px");

    fireEvent.pointerDown(divider(), { clientX: 232, button: 0, pointerId: 1 });
    fireEvent.pointerMove(divider(), { clientX: 320, pointerId: 1 });
    fireEvent.pointerUp(divider(), { clientX: 320, pointerId: 1 });

    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("320px");
    expect(localStorage.getItem("atlas.rail.width")).toBe("320");
  });
});
