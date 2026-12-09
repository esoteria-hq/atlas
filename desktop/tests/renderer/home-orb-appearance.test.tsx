import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { setTheme } from "../../src/renderer/store/theme";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const getContext = HTMLCanvasElement.prototype.getContext;

afterEach(() => {
  HTMLCanvasElement.prototype.getContext = getContext;
  act(() => setTheme("system"));
  localStorage.removeItem("atlas.appearance.theme");
});

it("draws the unconnected Home orb with light ink in Dark and keeps its Light ink", async () => {
  const inks = new WeakMap<HTMLCanvasElement, string>();
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", {
    value(this: HTMLCanvasElement) {
      return Object.defineProperty(
        { clearRect() {}, beginPath() {}, arc() {}, fill() {} },
        "fillStyle",
        { set: (value: string) => inks.set(this, value) },
      );
    },
  });
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );

  setTheme("light");
  const engine = new FakeEngine();
  engine.discovery = { ...engine.discovery, state: "waiting" };
  await openMainWindow({ engine });
  await screen.findByRole("button", { name: "Connect email" });
  const orb = () => screen.getByRole("main").querySelector("section > canvas");
  const canvas = orb();
  if (!(canvas instanceof HTMLCanvasElement)) throw new Error("Home orb is missing");
  await waitFor(() => expect(inks.get(canvas)).toMatch(/^rgba\(18,17,23,/));

  act(() => setTheme("dark"));
  expect(document.documentElement).toHaveAttribute("data-theme", "dark");
  await waitFor(() => expect(inks.get(canvas)).toMatch(/^rgba\(237,235,240,/));
  expect(orb()).toBe(canvas);

  act(() => setTheme("light"));
  await waitFor(() => expect(inks.get(canvas)).toMatch(/^rgba\(18,17,23,/));
  expect(orb()).toBe(canvas);
});
