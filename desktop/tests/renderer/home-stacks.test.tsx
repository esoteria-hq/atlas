// Home's stacks: a press opens a stack so that everything in it is read at once and any of it is
// one press away, the keyboard never leaves focus on a leaf behind another, a leaf's keys are its
// own, and what an open stack would cut through steps back.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { $themeChoice, setTheme } from "../../src/renderer/store/theme";
import { atlasWork } from "./fake-atlas-work";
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

async function twoStops() {
  const engine = new FakeEngine();
  for (const [id, title] of [
    ["one", "The pipeline read is stuck"],
    ["two", "The CRM sync is stuck"],
  ] as const)
    atlasWork(engine, id, {
      title,
      stuck: { fix: "try_again", reason: "HubSpot timed out." },
      needs_you: true,
    });
  const page = await openMainWindow({ engine });
  const region = await screen.findByRole("region", { name: "Needs you" });
  await within(region).findByRole("button", { name: "See all 2 in Needs you" });
  return { ...page, region };
}

it("keeps a leaf's keys inside it, and the way to all of them beside the stack's name", async () => {
  const { user, region } = await twoStops();
  const front = region.querySelector<HTMLElement>('[data-behind="0"] .home-leaf');
  if (!front) throw new Error("a leaf stands in front");
  // Over the leaf they lay under the stack's name, and a press on one opened the stack.
  const key = within(front).getByRole("button", { name: "Not now" });
  expect(key.closest(".home-leaf-keys")?.parentElement).toBe(front);
  await user.click(key);
  expect(region).not.toHaveAttribute("data-fan");
  expect(await screen.findByText(/^Set aside/)).toBeVisible();

  const all = within(region).getByRole("button", { name: /^All \d+$/ });
  expect(all.closest(".home-group-more")?.parentElement).toBe(region);
});

it("steps back whole what an open stack would cut through, and brings it back", async () => {
  const boxes: Record<string, [number, number, number, number]> = {
    // left, top, wide, tall
    "home-leaves": [300, 200, 372, 400],
    "home-stack-name": [300, 160, 372, 40],
    "home-ask": [200, 150, 600, 80],
  };
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const name = Object.keys(boxes).find((one) => this.classList.contains(one));
    return new DOMRect(...(name ? (boxes[name] ?? []) : [0, 0, 10, 10]));
  });
  const { user, region } = await threeUpdates();
  const ask = document.querySelector(".home-ask");
  expect(ask).not.toHaveAttribute("data-under");
  await user.click(opener(region));
  await waitFor(() => expect(ask).toHaveAttribute("data-under"));
  // The hour is clear of it, and stays.
  expect(document.querySelector("[data-home-head]")).not.toHaveAttribute("data-under");
  await user.keyboard("{Escape}");
  await waitFor(() => expect(ask).not.toHaveAttribute("data-under"));
  vi.restoreAllMocks();
});

it("puts an open stack away as the user begins to type, and the words are all in the box", async () => {
  const { user, region } = await threeUpdates();
  await user.click(opener(region));
  act(() => (document.activeElement as HTMLElement | null)?.blur());
  await user.keyboard("hi there");
  await waitFor(() => expect(region).not.toHaveAttribute("data-fan"));
  const box = screen.getByRole("textbox", { name: "Ask Atlas" });
  expect(box).toHaveValue("hi there");
  expect(box).toHaveFocus();
});

it("leaves the keyboard in the stack as its last row is put off", async () => {
  const { user, region } = await twoStops();
  await user.click(within(region).getByRole("button", { name: "See all 2 in Needs you" }));
  const rows = region.querySelectorAll<HTMLElement>(".home-leaf");
  const last = rows[rows.length - 1];
  if (!last) throw new Error("two rows stand open");
  const key = within(last).getByRole("button", { name: "Not now" });
  key.focus();
  await user.click(key);
  await waitFor(() => expect(last).not.toBeInTheDocument());
  await waitFor(() => expect(region).toContainElement(document.activeElement as HTMLElement));
});

it("goes between light and dark by one key on Home, dark being the dark the user last wore", async () => {
  setTheme("obsidian");
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(await screen.findByRole("button", { name: "Light theme" }));
  expect($themeChoice.get()).toBe("light");
  await user.click(await screen.findByRole("button", { name: "Dark theme" }));
  expect($themeChoice.get()).toBe("obsidian");
});
