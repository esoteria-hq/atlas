// The application menu in the main window (app/shell/use-menu-commands.ts): Back and Forward,
// Search, the rail's fold, Undo through ⌘Z's stack with the Edit menu told its name, and ⌘. as
// Escape in a dialog.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { GoItem } from "../../src/preload/bridge";
import type { MenuCommand } from "../../src/renderer/app/shell/use-menu-commands";
import { toast, toastWithUndo } from "../../src/renderer/components/toast";
import { clearUndo } from "../../src/renderer/store/undo";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";

afterEach(() => clearUndo());

/** main's menu: `send` plays a menu item chosen; `labels` is every Undo/Redo name it was told. */
function fakeMenu() {
  let listener: (cmd: MenuCommand) => void = () => undefined;
  const labels: [string | null, string | null][] = [];
  const navs: [boolean, boolean][] = [];
  const gos: (readonly GoItem[])[] = [];
  return {
    labels,
    gos,
    navs,
    send: (cmd: MenuCommand) => act(() => listener(cmd)),
    menu: {
      onCommand: (l: (cmd: MenuCommand) => void) => {
        listener = l;
        return () => {
          listener = () => undefined;
        };
      },
      setUndo: (undo: string | null, redo: string | null) => void labels.push([undo, redo]),
      setNav: (back: boolean, forward: boolean) => void navs.push([back, forward]),
      setGo: (items: readonly GoItem[]) => void gos.push(items),
    },
  };
}

async function openWithAcme() {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  const menu = fakeMenu();
  const opened = await openMainWindow({ engine, bridge: { menu: menu.menu } });
  await screen.findByRole("button", { name: "Acme" });
  return { ...opened, ...menu };
}

const rail = () => screen.getByRole("navigation", { name: "Atlas" });
const page = (name: string) => within(rail()).getByRole("button", { name });

describe("the menu's commands", () => {
  it("Back and Forward walk where the rep has been", async () => {
    const { user, send } = await openWithAcme();
    await user.click(page("Acme"));

    send("back");
    expect(page("Home")).toHaveAttribute("aria-current", "page");
    send("forward");
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
    // Nothing ahead: Forward stays.
    send("forward");
    expect(page("Acme")).toHaveAttribute("aria-current", "page");
  });

  it("tells the menu whether Back and Forward have somewhere to go, so they dim when not (R68)", async () => {
    const { user, send, navs } = await openWithAcme();
    // A fresh window has been nowhere: both dim.
    expect(navs.at(-1)).toEqual([false, false]);
    await user.click(page("Acme"));
    expect(navs.at(-1)).toEqual([true, false]);
    send("back");
    expect(navs.at(-1)).toEqual([false, true]);
  });

  it("gives the menu the rail's pages with keys fixed by the areas table (S3, R208)", async () => {
    const { gos } = await openWithAcme();
    expect(gos.at(-1)?.map((each) => [each.label, each.key])).toEqual([
      ["Home", "1"],
      ["Needs you", "2"],
      ["Make", "3"],
      ["Sales", "4"],
      ["Marketing", "5"],
      ["Finance", "6"],
      ["Operations", "7"],
      ["Calendar", "8"],
      ["Rolodex", "9"],
      ["Routines", "0"],
    ]);
  });

  it("Search opens and closes ⌘K, and ⌘. closes it as Escape does", async () => {
    const { send } = await openWithAcme();
    send("search");
    const dialog = await screen.findByRole("dialog", { name: "Search" });
    send("search");
    expect(dialog).not.toBeInTheDocument();

    send("search");
    await screen.findByRole("dialog", { name: "Search" });
    act(() => {
      fireEvent.keyDown(document.activeElement ?? document.body, { key: ".", metaKey: true });
    });
    expect(screen.queryByRole("dialog", { name: "Search" })).not.toBeInTheDocument();
  });

  it("folds the rail", async () => {
    const { send } = await openWithAcme();
    send("fold");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    send("fold");
    expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBeInTheDocument();
  });

  // 10.21 G5, G6 as the steward restated it: the menu's fold makes no shield; the keyboard's place
  // goes with the fold key when the key held it, whatever folded the rail, and nowhere else.
  const foldKey = () => document.querySelector<HTMLElement>("[data-rail-fold-key]");
  it("folds by the menu with the fold key focused: focus on the key in its new place, both ways, no shield", async () => {
    const { send } = await openWithAcme();
    for (const now of ["Expand sidebar", "Collapse sidebar"]) {
      foldKey()?.focus();
      send("fold");
      expect(foldKey()).toHaveAccessibleName(now);
      await waitFor(() => expect(document.activeElement).toBe(foldKey()));
      expect(document.querySelector("[data-rail-fold-shield]")).toBeNull();
    }
  });

  it("folds by the menu with another key focused: focus stays where it was", async () => {
    const { send } = await openWithAcme();
    const search = screen.getByRole("button", { name: /^Search or ask/ });
    search.focus();
    send("fold");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    await act(async () => undefined);
    expect(document.activeElement).toHaveAccessibleName(/^Search or ask/);
    send("fold");
    await act(async () => undefined);
    expect(document.activeElement).toHaveAccessibleName(/^Search or ask/);
  });
});

describe("Undo from the menu", () => {
  it("names the Edit menu's Undo, and reaches an older Undo after a newer toast took its place", async () => {
    const { send, labels } = await openWithAcme();
    const tag = vi.fn();
    const routine = vi.fn();
    act(() => toastWithUndo("Took “Investor” off Dana.", { label: "Remove tag", run: tag }));
    expect(labels.at(-1)).toEqual(["Undo Remove tag", null]);
    act(() =>
      toastWithUndo("Deleted Morning brief.", { label: "Delete Morning brief", run: routine }),
    );
    expect(labels.at(-1)).toEqual(["Undo Delete Morning brief", null]);
    // A plain toast takes the screen; both Undos stay on the stack.
    act(() => toast("Saved."));

    send("undo");
    expect(routine).toHaveBeenCalledOnce();
    expect(labels.at(-1)).toEqual(["Undo Remove tag", null]);
    send("undo");
    expect(tag).toHaveBeenCalledOnce();
    expect(labels.at(-1)).toEqual([null, null]);
    send("undo");
    expect(tag).toHaveBeenCalledOnce();
  });

  it("the toast's own Undo takes the entry off the stack, so it never runs twice", async () => {
    const { user, send } = await openWithAcme();
    const run = vi.fn();
    act(() => toastWithUndo("Deleted Morning brief.", { label: "Delete Morning brief", run }));
    await user.click(screen.getByRole("button", { name: /^Undo/ }));
    send("undo");
    expect(run).toHaveBeenCalledOnce();
  });

  it("⌘Z on a showing toast's Undo takes the toast down with it", async () => {
    const { send } = await openWithAcme();
    act(() =>
      toastWithUndo("Deleted Morning brief.", { label: "Delete Morning brief", run: vi.fn() }),
    );
    expect(screen.getByText("Deleted Morning brief.")).toBeInTheDocument();
    send("undo");
    expect(screen.queryByText("Deleted Morning brief.")).not.toBeInTheDocument();
  });

  it("in a text field, Undo is the field's own", async () => {
    const { user, send } = await openWithAcme();
    const run = vi.fn();
    const exec = vi.fn(() => true);
    Object.defineProperty(document, "execCommand", { value: exec, configurable: true });
    act(() => toastWithUndo("Deleted Morning brief.", { label: "Delete Morning brief", run }));
    await user.click(page("Acme"));
    await user.click(screen.getByRole("textbox", { name: "Message Atlas" }));

    send("undo");
    expect(exec).toHaveBeenCalledWith("undo");
    expect(run).not.toHaveBeenCalled();
    send("redo");
    expect(exec).toHaveBeenCalledWith("redo");
  });

  it("without the menu bridge, ⌘Z outside a field undoes", async () => {
    // A window with no menu bar of ours (the bridge leaves it out), so the page hears ⌘Z itself.
    await openMainWindow({ bridge: { menu: undefined } as never });
    const run = vi.fn();
    act(() => toastWithUndo("Deleted Morning brief.", { label: "Delete Morning brief", run }));
    act(() => {
      fireEvent.keyDown(document.body, { key: "z", metaKey: true });
    });
    expect(run).toHaveBeenCalledOnce();
  });
});
