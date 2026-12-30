// Home's stacks and its gallery: a press opens a stack so that everything in it is read at once
// and any of it is one press away, the keyboard never leaves focus on a leaf behind another, and
// the gallery sets the art and the light from Home.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { $themeChoice, setTheme } from "../../src/renderer/store/theme";
import { FakeEngine } from "./fake-engine";
import { did, minutesAgo, output } from "./home-today-world";
import { openMainWindow } from "./open-main-window";

// A stack stands as it was left for ten minutes: each test is an hour after the last.
let hour = 9;
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date(2026, 10, 4, hour++));
});
afterEach(() => {
  vi.useRealTimers();
  setTheme("light");
});

async function threeUpdates() {
  const engine = new FakeEngine();
  engine.trail.records = Array.from({ length: 3 }, (_, index) =>
    did({
      id: `card:${index}`,
      text: `Updated company ${index}`,
      origin: "crm",
      at: minutesAgo(index + 1),
      by: { kind: "auto_review", name: null },
    }),
  );
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  const region = await output();
  await within(region).findByRole("button", { name: /Updated company 0/ });
  return { ...page, region };
}

const inFront = (region: HTMLElement) =>
  region.querySelector('[data-behind="0"] button')?.getAttribute("aria-label") ?? "";
const leaf = (region: HTMLElement, n: number) =>
  within(region).getByRole("button", { name: new RegExp(`Updated company ${n}`) });
const opener = (region: HTMLElement) =>
  within(region).getByRole("button", { name: "See all 3 in Updates" });

it("opens with one press, and any of it with one more, which shuts it behind that one", async () => {
  const { user, region } = await threeUpdates();
  await user.click(opener(region));
  expect(within(region).getByRole("button", { name: "Close Updates" })).toHaveAttribute(
    "aria-expanded",
    "true",
  );
  await user.click(leaf(region, 2));
  expect(leaf(region, 2)).toHaveAttribute("aria-expanded", "true");
  expect(inFront(region)).toMatch(/company 2/);
  expect(region).not.toHaveAttribute("data-fan");
});

it("shuts on Escape, on its name and on a press anywhere else, opening nothing", async () => {
  const { user, region } = await threeUpdates();
  await user.click(opener(region));
  await user.keyboard("{Escape}");
  expect(region).not.toHaveAttribute("data-fan");
  await user.click(opener(region));
  await user.click(within(region).getByRole("button", { name: "Close Updates" }));
  expect(region).not.toHaveAttribute("data-fan");
  await user.click(opener(region));
  fireEvent.pointerDown(document.body, { clientX: 600, clientY: 300 });
  await waitFor(() => expect(region).not.toHaveAttribute("data-fan"));
  for (const n of [0, 1, 2]) expect(leaf(region, n)).toHaveAttribute("aria-expanded", "false");
});

it("brings what the keyboard comes to, to the front", async () => {
  const { user, region } = await threeUpdates();
  leaf(region, 0).focus();
  await user.keyboard("{ArrowRight}");
  expect(leaf(region, 1)).toHaveFocus();
  expect(inFront(region)).toMatch(/company 1/);
  await user.keyboard("{Enter}");
  expect(leaf(region, 1)).toHaveAttribute("aria-expanded", "true");
});

it("takes a press meant for its name for none of the rows it brought up", async () => {
  const { user, region } = await threeUpdates();
  await user.click(opener(region));
  // The second press of a pair lands where a row has come to stand.
  fireEvent.click(leaf(region, 2), { detail: 2 });
  expect(leaf(region, 2)).toHaveAttribute("aria-expanded", "false");
  expect(region).toHaveAttribute("data-fan");
  await user.click(leaf(region, 2));
  expect(leaf(region, 2)).toHaveAttribute("aria-expanded", "true");
});

it("keeps the arrows inside while it is open, and shuts as the keyboard goes on", async () => {
  const { user, region } = await threeUpdates();
  opener(region).focus();
  await user.keyboard("{Enter}{ArrowDown}");
  expect(leaf(region, 0)).toHaveFocus();
  await user.keyboard("{ArrowDown}{ArrowDown}{ArrowDown}{ArrowDown}");
  expect(leaf(region, 2)).toHaveFocus();
  await user.keyboard("{Home}");
  expect(leaf(region, 0)).toHaveFocus();
  act(() => screen.getByRole("button", { name: /theme$/ }).focus());
  await waitFor(() => expect(region).not.toHaveAttribute("data-fan"));
});

it("goes between light and dark by one key on Home, dark being the dark the user last wore", async () => {
  setTheme("obsidian");
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(await screen.findByRole("button", { name: "Light theme" }));
  expect($themeChoice.get()).toBe("light");
  await user.click(await screen.findByRole("button", { name: "Dark theme" }));
  expect($themeChoice.get()).toBe("obsidian");
});
