// Hovering the collapsed rail pops it out over the page without pinning it open.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const topBar = () => screen.getByRole("banner");
const shellGrid = () => rail().closest<HTMLElement>("[style*='--rail-width']");

function windowWidth(px: number) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query.split(" and ").every((part) => {
      const [, kind, value] = /\((min|max)-width:\s*(\d+)px\)/.exec(part) ?? [];
      return kind === "min" ? px >= Number(value) : kind === "max" ? px <= Number(value) : false;
    }),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

function hoverEnter(target: Element, pointerType: "mouse" | "touch" = "mouse") {
  fireEvent.pointerEnter(target, { pointerType });
}

function hoverLeave(target: Element, pointerType: "mouse" | "touch" = "mouse") {
  fireEvent.pointerLeave(target, { pointerType });
}

afterEach(() => {
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("hover-to-peek collapsed rail", () => {
  it("pops out on mouse hover without shifting the grid or pinning, and collapses when the mouse leaves", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme renewal");
    await openMainWindow({ engine });

    expect(rail()).not.toHaveAttribute("data-rail-peeking");
    expect(within(rail()).queryByText("Home")).toBeNull();
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("64px");

    hoverEnter(rail());
    await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
    expect(within(rail()).getByText("Home")).toBeVisible();
    expect(await within(rail()).findByText("Acme renewal")).toBeVisible();
    expect(within(rail()).getByRole("button", { name: "Expand sidebar" })).toBeVisible();
    // Floating overlay: layout track and saved fold state stay collapsed.
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("64px");
    expect(localStorage.getItem("atlas.rail.folded")).toBe("1");

    hoverLeave(rail());
    await waitFor(() => expect(rail()).not.toHaveAttribute("data-rail-peeking"));
    expect(within(rail()).queryByText("Home")).toBeNull();
  });

  it("stays collapsed right after clicking Collapse until the mouse leaves and re-enters", async () => {
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    hoverEnter(rail());
    await user.click(within(rail()).getByRole("button", { name: "Collapse sidebar" }));
    expect(within(rail()).queryByText("Home")).toBeNull();

    // Pointer still inside the rail after collapsing: must not pop right back out.
    await new Promise((resolve) => setTimeout(resolve, 200));
    expect(rail()).not.toHaveAttribute("data-rail-peeking");
    expect(within(rail()).queryByText("Home")).toBeNull();

    // Leaving and hovering back in pops it out normally.
    hoverLeave(rail());
    hoverEnter(rail());
    await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
    expect(within(rail()).getByText("Home")).toBeVisible();
  });

  it("stays popped out while a rail menu is open, then collapses once the menu closes and pointer is away", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const { user } = await openMainWindow({ engine: new FakeEngine() });
    const nav = rail();

    hoverEnter(nav);
    await waitFor(() => expect(nav).toHaveAttribute("data-rail-peeking"));

    await user.click(within(nav).getByRole("button", { name: "Work areas" }));
    const workMenu = await screen.findByRole("menu", { name: "Work areas" });

    // Moving the pointer off the rail onto the floating Work menu keeps the rail open.
    hoverLeave(nav);
    await new Promise((resolve) => setTimeout(resolve, 260));
    expect(nav).toHaveAttribute("data-rail-peeking");

    await user.click(within(workMenu).getByRole("menuitem", { name: "Sales" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Sales" })).toBeVisible();

    // Pointer is now over the page outside the rail: it collapses back.
    fireEvent.pointerMove(window, { clientX: 500, clientY: 300, pointerType: "mouse" });
    await waitFor(() => expect(nav).not.toHaveAttribute("data-rail-peeking"));
  });

  it("clicking Expand sidebar while peeking pins the sidebar open permanently", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const { user } = await openMainWindow({ engine: new FakeEngine() });

    hoverEnter(rail());
    await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));

    await user.click(within(rail()).getByRole("button", { name: "Expand sidebar" }));
    expect(rail()).not.toHaveAttribute("data-rail-peeking");
    expect(within(rail()).getByRole("button", { name: "Collapse sidebar" })).toBeVisible();
    expect(shellGrid()?.style.getPropertyValue("--rail-width")).toBe("232px");
    expect(localStorage.getItem("atlas.rail.folded")).toBe("0");

    hoverLeave(rail());
    await new Promise((resolve) => setTimeout(resolve, 260));
    expect(within(rail()).getByText("Home")).toBeVisible();
  });

  it("ignores touch pointer entry and closes peeking on Escape", async () => {
    localStorage.setItem("atlas.rail.folded", "1");
    const { user } = await openMainWindow({ engine: new FakeEngine() });

    hoverEnter(rail(), "touch");
    await new Promise((resolve) => setTimeout(resolve, 200));
    expect(rail()).not.toHaveAttribute("data-rail-peeking");

    hoverEnter(rail(), "mouse");
    await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(rail()).not.toHaveAttribute("data-rail-peeking"));
  });

  it.each(["darwin", "linux"] as const)(
    "drops all window drag regions while peeking on %s and restores them on leave or pin",
    async (platform) => {
      localStorage.setItem("atlas.rail.folded", "1");
      const { user } = await openMainWindow({ engine: new FakeEngine(), platform });

      expect(topBar().querySelector(".drag")).not.toBeNull();
      if (platform === "darwin") {
        expect(rail().querySelector("[data-rail-lights]")).toHaveClass("drag");
      }

      hoverEnter(rail());
      await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
      expect(document.querySelectorAll(".drag")).toHaveLength(0);
      expect(rail()).toHaveClass("no-drag");
      expect(
        within(rail()).getByRole("button", { name: "Expand sidebar" }).closest(".no-drag"),
      ).not.toBeNull();

      hoverLeave(rail());
      await waitFor(() => expect(rail()).not.toHaveAttribute("data-rail-peeking"));
      expect(topBar().querySelector(".drag")).not.toBeNull();
      if (platform === "darwin") {
        expect(rail().querySelector("[data-rail-lights]")).toHaveClass("drag");
      }

      hoverEnter(rail());
      await waitFor(() => expect(rail()).toHaveAttribute("data-rail-peeking"));
      expect(document.querySelectorAll(".drag")).toHaveLength(0);

      await user.click(within(rail()).getByRole("button", { name: "Expand sidebar" }));
      expect(rail()).not.toHaveAttribute("data-rail-peeking");
      expect(topBar().querySelector(".drag")).not.toBeNull();
      if (platform === "darwin") {
        expect(rail().querySelector("[data-rail-lights]")).toHaveClass("drag");
      }
    },
  );

  it.each(["darwin", "linux"] as const)(
    "drops window drag regions while the narrow menu drawer is open on %s and restores them on close",
    async (platform) => {
      windowWidth(600);
      const { user } = await openMainWindow({ engine: new FakeEngine(), platform });

      expect(topBar().querySelector(".drag")).not.toBeNull();

      await user.click(screen.getByRole("button", { name: "Menu" }));
      expect(document.querySelectorAll(".drag")).toHaveLength(0);
      expect(rail()).toHaveClass("no-drag");
      expect(
        within(rail()).getByRole("button", { name: "Close menu" }).closest(".no-drag"),
      ).not.toBeNull();

      await user.click(within(rail()).getByRole("button", { name: "Close menu" }));
      expect(topBar().querySelector(".drag")).not.toBeNull();
      if (platform === "darwin") {
        expect(document.querySelector("[data-rail-lights]")).toHaveClass("drag");
      }
    },
  );
});
