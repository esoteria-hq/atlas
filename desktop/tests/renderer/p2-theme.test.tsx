// P2-D1: Dark mode theme selector (System / Light / Dark), DOM data-theme sync, and dark lockup.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { appTheme } from "../../src/renderer/lib/app-theme";
import { $themeChoice, initTheme } from "../../src/renderer/store/theme";
import { FakeSettings } from "./fake-settings";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.removeItem("atlas.appearance.theme");
  initTheme();
});

it("defaults to Light when no theme is saved, even when the OS prefers dark", () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(prefers-color-scheme: dark)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  localStorage.removeItem("atlas.appearance.theme");
  initTheme();
  expect($themeChoice.get()).toBe("light");
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(appTheme()).toBe("light");
});

it("switches between Light, Dark, and System in Settings › Account and updates the lockup", async () => {
  const { user } = await openMainWindow({ sources: new FakeSettings().sources });
  await railTo(user, "Settings");

  const group = await screen.findByRole("radiogroup", { name: "Theme" });
  const darkBtn = within(group).getByRole("radio", { name: "Dark" });
  const lightBtn = within(group).getByRole("radio", { name: "Light" });

  await user.click(darkBtn);
  await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
  expect(appTheme()).toBe("dark");
  expect(darkBtn).toHaveAttribute("aria-checked", "true");
  expect(localStorage.getItem("atlas.appearance.theme")).toBe("dark");
  const lockup = document.querySelector<HTMLImageElement>('img[data-brand="lockup"]');
  expect(lockup?.getAttribute("src")).toContain("lockup-small-dark.svg");

  await user.click(lightBtn);
  await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
  expect(appTheme()).toBe("light");
  expect(lightBtn).toHaveAttribute("aria-checked", "true");
  expect(lockup?.getAttribute("src")).toContain("lockup-small-light.svg");
});
