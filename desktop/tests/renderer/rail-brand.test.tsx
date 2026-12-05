// Builder C, A-R20 (audit/FIX-SPEC-AREAS.md): open, the lockup is 40 px tall on Mac and
// elsewhere, on a row of its own; on a Mac that row is under the traffic lights' row, which drags
// the window, with the fold key at its right end. Folded, the mark alone at 20 px. Under 760 px of
// window height the open rail's rows stand 30 px apart (fix round item 21).
import { cleanup, render, screen, within } from "@testing-library/react";
import lockupFlat from "../../src/renderer/assets/brand/lockup-small-light.svg";
import lockupLit from "../../src/renderer/assets/brand/lockup-small-lit-light.svg";
import markFlat from "../../src/renderer/assets/brand/mark-small-light.svg";
import { Lockup } from "../../src/renderer/components/brand";
import { TakeoverFrame } from "../../src/renderer/components/takeover";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { SHORT_OPEN_ROWS } from "../../src/renderer/app/shell/Rail";
import { SHORT_FOLDED_ROW } from "../../src/renderer/app/shell/RailRow";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const lockup = () => within(rail()).getByRole("img", { name: "Atlas by esoteria" });

afterEach(() => localStorage.clear());

it("open on a Mac: the lockup is 40 px tall on its own row under the traffic lights", async () => {
  await openMainWindow({ platform: "darwin" });
  const image = lockup();
  expect(image.style.height).toBe("40px");
  const brand = image.closest("[data-rail-brand]");
  expect(brand).not.toBeNull();
  // Its row is 44 px and starts 49 px down, under the lights; nothing pushes it aside for them.
  expect(brand).toHaveClass("h-11");
  expect(brand?.className).not.toMatch(/pl-\[/);
  // Room for the whole 167 px drawing: the fold key at the row's right edge, an 8 px gap (the
  // drawing was squeezed to 159 px wide with the row's right padding and a 10 px gap).
  expect(brand).toHaveClass("pr-0", "gap-2");
  // V-R17: the brand row starts at 49 px, so the mark keeps its clear space from the lights.
  expect(brand?.parentElement).toHaveClass("pt-[49px]");
  const lights = rail().querySelector("[data-rail-lights]");
  expect(lights).toHaveClass("drag", "h-[49px]", "w-full");
  expect(lights?.contains(image)).toBe(false);
  // The fold key sits at the brand row's right end.
  const fold = within(brand as HTMLElement).getByRole("button", { name: "Collapse sidebar" });
  expect(fold).toHaveClass("ml-auto");
});

it("open elsewhere: the lockup is 40 px tall too, with no lights' row", async () => {
  await openMainWindow({ platform: "win32" });
  expect(lockup().style.height).toBe("40px");
  expect(rail().querySelector("[data-rail-lights]")).toBeNull();
});

it("open in full screen on a Mac (no lights): 40 px", async () => {
  await openMainWindow({ platform: "darwin", fullScreen: true });
  expect(lockup().style.height).toBe("40px");
});

it("folded: the mark alone at 20 px, in the open head's box (10.21 G1)", async () => {
  localStorage.setItem("atlas.rail.folded", "1");
  await openMainWindow({ platform: "darwin" });
  const home = within(rail()).getByRole("button", { name: "Atlas home" });
  expect(within(home).queryByRole("img", { name: "Atlas by esoteria" })).toBeNull();
  const mark = home.querySelector("img");
  expect(mark).toHaveAttribute("width", "20");
  expect(mark).toHaveAttribute("height", "20");
});

// M11 (RULINGS-AREAS, fix round item 21): under 760 px of window height the open rail's rows are
// 30 px tall and stand 30 px apart, so at least two chats are whole at 1024x720 (measured live).
// Folded, R211's own short rules stay.
describe("the open rail's rows under 760 px of window height", () => {
  const groups = () =>
    [
      rail().querySelector<HTMLElement>("[data-rail-pages]"),
      ...rail().querySelectorAll<HTMLElement>('[role="group"]'),
      rail().querySelector<HTMLElement>("[data-rail-foot]"),
    ].filter((group): group is HTMLElement => group !== null);

  // V-R17 restates M11: open rows are 29 px under 760 px (31 px, with 2 px between, above), 1 px
  // less each to pay for the lockup's clear space.
  it("each row is 29 px tall there, with no gap between rows", async () => {
    await openMainWindow({ platform: "darwin" });
    const home = within(rail()).getByRole("button", { name: "Home" });
    expect(home).toHaveClass("h-[31px]", "[@media(max-height:760px)]:h-[29px]");
    const all = groups();
    const named = (group: HTMLElement) =>
      group.getAttribute("aria-label") ??
      (group.hasAttribute("data-rail-pages") ? "pages" : "foot");
    expect(all.map(named)).toEqual(["pages", "Today", "Work areas", "Records", "foot"]);
    for (const group of all) expect(group).toHaveClass("gap-0.5", SHORT_OPEN_ROWS);
  });

  it("folded, the rows take the open rail's sizes, and R211's short rows only under their ceiling (10.21 G3, G4)", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    await openMainWindow({ platform: "darwin" });
    for (const group of groups()) expect(group).toHaveClass("gap-0.5", SHORT_OPEN_ROWS);
    const home = within(rail()).getByRole("button", { name: "Home" });
    expect(home).toHaveClass(SHORT_FOLDED_ROW);
    expect(home).toHaveClass("h-[31px]", "[@media(max-height:760px)]:h-[29px]");
    expect(home).not.toHaveClass("h-8");
  });
});

// V-R17 (FIX-SPEC-VISUAL; live, audit/VERIFY-VISUAL.md item 4: 4.0 pt before): the open rail's
// mark keeps the brand's clear space, half its 32.8 px diameter, 16.4 pt, under the traffic lights,
// whose lowest edge is at 35 (main/windows.ts: y 21, 14 tall). Measured in the preview at 1280x800:
// 3 chats whole; at 1024x720: 2 (audit/BRAND-LEDGER.md section 9).
it("keeps the lockup's mark 16.4 pt or more under the traffic lights", () => {
  const svg = readFileSync(
    resolve(__dirname, "../../src/renderer/assets/brand/lockup-small-lit-light.svg"),
    "utf8",
  );
  const height = Number(/viewBox="[\d.]+ [\d.]+ [\d.]+ ([\d.]+)"/.exec(svg)?.[1]);
  const shift = Number(/<g transform="translate\([\d.]+ ([\d.]+)\)">/.exec(svg)?.[1] ?? 0);
  const top = Math.min(
    ...[...svg.matchAll(/cy="([\d.]+)" r="([\d.]+)"/g)].map((m) => Number(m[1]) - Number(m[2])),
  );
  const markTop = 49 + (44 - 40) / 2 + ((top + shift) * 40) / height;
  expect(markTop - 35).toBeGreaterThanOrEqual(16.4);
});

// R214 on the open rail too (Fable, 2026-11-13; RULINGS-AREAS): the head and the foot are pinned
// and whole at every height; only the middle, the pages and the chats, scrolls. Measured live:
// at 840x560 opened by its key the foot ends at 548 px; 1280x800 keeps 3 chats, 1024x720 keeps 2.
describe("the open rail's middle", () => {
  it("holds the pages and the chats in one scrolling middle, outside the head and the foot", async () => {
    await openMainWindow({ platform: "darwin" });
    const middle = rail().querySelector<HTMLElement>("[data-rail-open-middle]");
    expect(middle).not.toBeNull();
    expect(middle).toHaveClass("min-h-0", "overflow-y-auto", "flex-1");
    const foot = rail().querySelector<HTMLElement>("[data-rail-foot]");
    const brand = rail().querySelector<HTMLElement>("[data-rail-brand]");
    const search = within(rail()).getByRole("button", { name: /^Search or ask/ });
    // The foot, the brand and search are outside it, so they never scroll away.
    for (const pinned of [foot, brand, search]) expect(middle?.contains(pinned)).toBe(false);
    expect(foot).toHaveClass("flex-none");
    // The pages, the Work row among them, and the chats are inside it.
    expect(middle?.querySelector("[data-rail-pages]")).toContainElement(
      within(rail()).getByRole("button", { name: "Work" }),
    );
    expect(middle?.querySelector("#rail-sessions")).not.toBeNull();
    // The chats keep a floor of their label row and one chat, and take the rest of the room.
    expect(middle?.querySelector("[data-rail-chats-room]")).toHaveClass(
      "min-h-24",
      "flex-[1_1_0px]",
    );
  });

  it("folded, the middle is R214's own, unchanged", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    await openMainWindow({ platform: "darwin" });
    expect(rail().querySelector("[data-rail-open-middle]")).toBeNull();
    expect(rail().querySelector("[data-rail-middle]")).not.toBeNull();
  });
});

// S-39 (V-P1): the lit small cut where the lockup is drawn 40 px tall; the flat mark at 20 px.
describe("which drawing the rail and the takeover draw", () => {
  it("open, the rail draws the lit small lockup; folded, the flat mark", async () => {
    await openMainWindow({ platform: "darwin" });
    expect(lockup().getAttribute("src")).toBe(lockupLit);
    expect(lockupLit).not.toBe(lockupFlat);
    cleanup();
    localStorage.setItem("atlas.rail.folded", "1");
    await openMainWindow({ platform: "darwin" });
    const mark = within(rail()).getByRole("button", { name: "Atlas home" }).querySelector("img");
    expect(mark?.getAttribute("src")).toBe(markFlat);
  });

  it("a takeover header draws the lit lockup at 40 px", () => {
    render(<TakeoverFrame>{null}</TakeoverFrame>);
    const image = screen.getByRole("img", { name: "Atlas by esoteria" });
    expect(image.style.height).toBe("40px");
    expect(image.getAttribute("src")).toBe(lockupLit);
  });

  it("under 40 px tall, the lockup is the flat small cut", () => {
    render(<Lockup size={18} />);
    expect(screen.getByRole("img", { name: "Atlas by esoteria" }).getAttribute("src")).toBe(
      lockupFlat,
    );
  });
});
