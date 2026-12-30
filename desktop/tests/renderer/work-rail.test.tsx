// The rail's pages: the user's day, their business and Atlas itself, three groups a screen reader
// hears by name (the Work row's own tests are rail-menus.test.tsx); its fold and its pinned head
// and foot.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SHORT_OPEN_ROWS } from "../../src/renderer/app/shell/Rail";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });

it("reads the pages as the user's day, their business and Atlas, in that order", async () => {
  await openMainWindow({ engine: new FakeEngine() });
  const pages = rail().querySelector<HTMLElement>("[data-rail-pages]");
  if (!pages) throw new Error("no rail pages");
  const groups = within(pages).getAllByRole("group");
  expect(
    groups.map((group) => [
      group.getAttribute("aria-label"),
      [...group.querySelectorAll("button")].map(
        (b) => b.textContent || b.getAttribute("aria-label"),
      ),
    ]),
  ).toEqual([
    ["Your day", ["Home", "Needs you", "Calendar"]],
    ["Your business", ["Work", "Work areas", "People", "Library"]],
    ["Atlas", ["Routines", "Plugins"]],
  ]);
  expect(pages.querySelectorAll("button")).toHaveLength(9);
  const words = rail().textContent ?? "";
  for (const absent of ["Documents", "All chats", "Activity"]) expect(words).not.toContain(absent);
});

it("lights the Calendar's, Library's and Routines' own rows on their pages", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  for (const name of ["Calendar", "Library", "Routines"]) {
    await user.click(within(rail()).getByRole("button", { name }));
    const lit = rail().querySelectorAll('[data-rail-pages] [aria-current="page"]');
    expect([...lit].map((row) => row.getAttribute("aria-label"))).toEqual([name]);
  }
});

it("scrolls the open rail and chat list cleanly without a cloudy fade mask", async () => {
  const engine = new FakeEngine();
  for (const n of [1, 2, 3, 4, 5, 6])
    engine.seed(`chat-${n}`, [["rep", `Question ${n}`]], `Chat ${n}`);
  await openMainWindow({ engine });
  const middle = rail().querySelector<HTMLElement>("[data-rail-open-middle]");
  const list = await waitFor(() => {
    const found = document.querySelector<HTMLElement>("[data-rail-chats]");
    if (!found) throw new Error("no chat list");
    return found;
  });
  for (const scroller of [middle, list]) {
    expect(scroller).not.toBeNull();
    expect(scroller).toHaveClass("overflow-y-auto");
    expect(scroller).not.toHaveAttribute("data-fade-scroll");
    expect(scroller?.className).not.toContain("mask-image");
  }
});

it("folded, pins the head and the foot and scrolls only the middle without a fade mask", async () => {
  const { user } = await openMainWindow({ engine: new FakeEngine() });
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const middle = rail().querySelector<HTMLElement>("[data-rail-middle]");
  if (!middle) throw new Error("no middle");
  for (const name of ["Home", "Needs you", "Work", "People"])
    expect(within(middle).getByRole("button", { name })).toBeTruthy();
  expect(within(middle).getByRole("button", { name: /^Chats/ })).toBeTruthy();
  expect(within(middle).queryByRole("button", { name: "Search or ask" })).toBeNull();
  for (const name of ["Activity", "Connectors", "Settings"])
    expect(within(middle).queryByRole("button", { name })).toBeNull();
  expect(middle).toHaveClass("overflow-y-auto");
  expect(middle).not.toHaveAttribute("data-fade-scroll");
  expect(middle.className).not.toContain("mask-image");
});

/** A window whose width the test changes, telling each media query that changed with it. */
function resizableWindow(px: number) {
  let width = px;
  const fits = (query: string) =>
    query.split(" and ").every((part) => {
      const [, kind, value] = /\((min|max)-width:\s*(\d+)px\)/.exec(part) ?? [];
      return kind === "min"
        ? width >= Number(value)
        : kind === "max"
          ? width <= Number(value)
          : false;
    });
  const told = new Map<string, Set<() => void>>();
  vi.stubGlobal("matchMedia", (query: string) => ({
    get matches() {
      return fits(query);
    },
    addEventListener: (_: string, heard: () => void) => {
      told.set(query, (told.get(query) ?? new Set()).add(heard));
    },
    removeEventListener: (_: string, heard: () => void) => told.get(query)?.delete(heard),
  }));
  return {
    resize(next: number) {
      const before = new Map([...told.keys()].map((query) => [query, fits(query)]));
      width = next;
      for (const [query, heard] of told)
        if (fits(query) !== before.get(query)) for (const tell of heard) tell();
    },
  };
}

const rect = (top: number, bottom: number) =>
  ({ top, bottom, height: bottom - top, left: 0, right: 64, width: 64, x: 0, y: top }) as DOMRect;

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.keyboard;
});

it("marks the folded Chats button while a chat is open", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme renewal");
  const { user } = await openMainWindow({ engine });
  const acme = await within(rail()).findByRole("button", { name: "Acme renewal" });
  await user.click(acme);
  await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
  const mark = within(rail()).getByRole("button", { name: /^Chats/ });
  expect(mark).toHaveAttribute("data-rail-here", "");
  await user.click(within(rail()).getByRole("button", { name: "Home" }));
  expect(within(rail()).getByRole("button", { name: /^Chats/ })).not.toHaveAttribute(
    "data-rail-here",
  );
});

describe("the fold (10.21 G1 to G6)", () => {
  const foldKey = () => rail().querySelector<HTMLElement>("[data-rail-fold-key]");
  const shield = () => document.querySelector("[data-rail-fold-shield]");
  /** What a press at (x, y) lands on: the shield where it is drawn, fixed over the rail, or else
   * `below`, the key now drawn there. */
  const pressedAt = (x: number, y: number, below: HTMLElement): HTMLElement => {
    const kept = shield();
    if (!(kept instanceof HTMLElement)) return below;
    const px = (side: string) => Number.parseFloat(kept.style.getPropertyValue(side));
    const across = x >= px("left") && x <= px("left") + px("width");
    const down = y >= px("top") && y <= px("top") + px("height");
    return across && down ? kept : below;
  };

  it("folded rows carry the open rows' heights", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    const sizes = (name: string) =>
      within(rail())
        .getByRole("button", { name })
        .className.split(" ")
        .filter((c) => /^(\[@media\(max-height:760px\)\]:)?h-/.test(c));
    const open = ["Home", "People", "Work", "Search or ask"].map(sizes);
    expect(open[0]).toEqual(["h-[31px]", "[@media(max-height:760px)]:h-[29px]"]);
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    expect(["Home", "People", "Work", "Search or ask"].map(sizes)).toEqual(open);
    const chats = within(rail()).getByRole("button", { name: /^Chats/ });
    expect(chats).toHaveClass("h-[31px]", "[@media(max-height:760px)]:h-[29px]");
    for (const name of ["Your day", "Your business", "Atlas"])
      expect(within(rail()).getByRole("group", { name })).toHaveClass(SHORT_OPEN_ROWS);
    expect(rail().querySelector("[data-rail-pages]")).toHaveClass(
      "gap-2",
      "[@media(max-height:760px)]:gap-1.5",
    );
    expect(rail().querySelector("[data-rail-foot]")).toHaveClass(SHORT_OPEN_ROWS);
  });

  it("folded, the head is the open head's box and holds Atlas home and no fold key; the fold key is first in the foot", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine(), platform: "darwin" });
    const brand = () => rail().querySelector<HTMLElement>("[data-rail-brand]");
    expect(brand()?.contains(foldKey())).toBe(true);
    expect(
      rail().querySelector("[data-rail-foot]")?.querySelector("[data-rail-fold-key]"),
    ).toBeNull();
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    expect(brand()?.parentElement).toHaveClass("pt-[49px]");
    expect(brand()?.parentElement).not.toHaveClass("pt-12");
    expect(brand()).toHaveClass("h-11", "justify-center", "px-0");
    expect(brand()).not.toHaveClass("flex-col");
    expect(within(brand() as HTMLElement).getByRole("button", { name: "Atlas home" })).toBeTruthy();
    expect(brand()?.querySelector("[data-rail-fold-key]")).toBeNull();
    const foot = rail().querySelector<HTMLElement>("[data-rail-foot]");
    expect(foot?.firstElementChild).toBe(foldKey());
    expect(foldKey()).toHaveAccessibleName("Expand sidebar");
    expect(foldKey()).toHaveClass("self-center");
  });

  it("a pointer press leaves a shield at the key's box until the pointer leaves it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    fireEvent.click(foldKey() as HTMLElement, { detail: 1 });
    expect(within(rail()).getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    const kept = shield();
    expect(kept).not.toBeNull();
    expect(kept).toHaveAttribute("aria-hidden", "true");
    expect(kept).toHaveClass("no-drag", "fixed", "z-60");
    fireEvent.pointerLeave(kept as Element);
    expect(shield()).toBeNull();
  });

  it("folds by the window's width with the fold key focused: focus on the key in its new place, both ways", async () => {
    const shown = resizableWindow(1200);
    await openMainWindow({ engine: new FakeEngine() });
    for (const [width, now] of [
      [900, "Expand sidebar"],
      [1200, "Collapse sidebar"],
    ] as const) {
      foldKey()?.focus();
      act(() => shown.resize(width));
      expect(foldKey()).toHaveAccessibleName(now);
      await waitFor(() => expect(document.activeElement).toBe(foldKey()));
    }
  });

  it("a second press where the key was drawn presses nothing: the rail stays folded, the page and focus stay", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    await user.click(within(rail()).getByRole("button", { name: "People" }));
    const key = within(rail()).getByRole("button", { name: "Collapse sidebar" });
    vi.spyOn(key, "getBoundingClientRect").mockReturnValue(rect(12, 40));
    await user.click(key);
    const focused = document.activeElement;
    const atlasHome = within(rail()).getByRole("button", { name: "Atlas home" });

    const [x, y] = [32, 26];
    await user.pointer([
      { coords: { clientX: x, clientY: y }, target: pressedAt(x, y, atlasHome) },
      { keys: "[MouseLeft]" },
    ]);

    expect(foldKey()).toHaveAccessibleName("Expand sidebar");
    expect(within(rail()).getByRole("button", { name: "People" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(document.activeElement).toBe(focused);
  });

  it("drops the shield once the pointer moves outside its box, though it never came over it", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    vi.spyOn(foldKey() as HTMLElement, "getBoundingClientRect").mockReturnValue(rect(615, 643));
    fireEvent.click(foldKey() as HTMLElement, { detail: 1 });
    expect(shield()).not.toBeNull();
    fireEvent.pointerMove(window, { clientX: 32, clientY: 629 });
    expect(shield()).not.toBeNull();
    fireEvent.pointerMove(window, { clientX: 700, clientY: 300 });
    expect(shield()).toBeNull();
  });

  it("a press that is not the pointer's makes no shield and keeps the keyboard on the key, both ways", async () => {
    await openMainWindow({ engine: new FakeEngine() });
    for (const now of ["Expand sidebar", "Collapse sidebar"]) {
      (foldKey() as HTMLElement).focus();
      fireEvent.click(foldKey() as HTMLElement, { detail: 0 });
      expect(shield()).toBeNull();
      await waitFor(() => expect(document.activeElement).toBe(foldKey()));
      expect(foldKey()).toHaveAccessibleName(now);
    }
  });
});
