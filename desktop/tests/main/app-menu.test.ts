// The Mac's menu bar, the Dock's badge and the main window's right click, as templates.
import type { MenuItemConstructorOptions } from "electron";
import { describe, expect, it, vi } from "vitest";
import {
  type AppMenuPorts,
  type AppMenuState,
  appMenuTemplate,
  dockBadge,
  goItems,
} from "../../src/main/app-menu";
import { type GoItem } from "../../src/preload/bridge";
import { contextMenuTemplate } from "../../src/main/context-menu";

vi.mock("electron", () => ({ app: {}, ipcMain: {}, Menu: {}, clipboard: {} }));

const GO: GoItem[] = [
  { page: "home", label: "Home", key: "1" },
  { page: "approvals", label: "Needs you", key: "2" },
  { page: "make", label: "Make", key: "3" },
  { page: "sales", label: "Sales", key: "4" },
  { page: "marketing", label: "Marketing", key: "5" },
  { page: "finance", label: "Finance", key: "6" },
  { page: "operations", label: "Operations", key: "7" },
  { page: "calendar", label: "Calendar", key: "8" },
  { page: "rolodex", label: "People", key: "9" },
  { page: "routines", label: "Routines", key: "0" },
];

const AT_REST: AppMenuState = {
  undo: null,
  redo: null,
  developer: false,
  back: false,
  forward: false,
  voice: [{ label: "Start dictation (fn)" }, { label: "Compose", accelerator: "Alt+Space" }],
  go: GO,
};

function bar(state: Partial<AppMenuState> = {}) {
  const ports = {
    open: vi.fn<AppMenuPorts["open"]>(),
    command: vi.fn<AppMenuPorts["command"]>(),
    debugReport: vi.fn<AppMenuPorts["debugReport"]>(),
  };
  const menus = appMenuTemplate({ ...AT_REST, ...state }, ports);
  const menu = (name: string) => {
    const found = menus.find((each) => each.label === name || each.role === name);
    if (!found || !Array.isArray(found.submenu)) throw new Error(`no ${name} menu`);
    return found.submenu as MenuItemConstructorOptions[];
  };
  const item = (name: string, label: string) => {
    const found = menu(name).find((each) => each.label === label);
    if (!found) throw new Error(`no ${label} in ${name}`);
    return found;
  };
  const click = (name: string, label: string) => (item(name, label).click as () => void)();
  return { menus, menu, item, click, ports };
}

function press(item: MenuItemConstructorOptions | undefined) {
  if (typeof item?.click !== "function") throw new Error("no such menu item, or it does nothing");
  (item.click as () => void)();
}

const shown = (items: MenuItemConstructorOptions[]) =>
  items.map((each) => each.label ?? each.role ?? each.type);

describe("the menu bar", () => {
  it("sends feedback and saves a debug report from Help", () => {
    const { menu, item, click, ports } = bar();
    expect(shown(menu("help"))).toEqual(["Send Feedback…", "Save a debug report…"]);
    expect(item("help", "Send Feedback…").id).toBe("help-send-feedback");
    expect(item("help", "Save a debug report…").id).toBe("help-debug-report");

    click("help", "Send Feedback…");
    expect(ports.command).toHaveBeenCalledWith("feedback");

    click("help", "Save a debug report…");
    expect(ports.debugReport).toHaveBeenCalledTimes(1);
  });

  it("keeps only a well-formed Go list from the window", () => {
    expect(goItems("nope")).toEqual([]);
    expect(
      goItems([
        { page: "sales", label: "Sales", key: "4" },
        { page: "Sales!", label: "Sales", key: "4" },
        { page: "finance", label: "", key: "6" },
        { page: "finance", label: "Finance", key: "66" },
        { page: "make", label: "Make", key: "4" },
        null,
      ]),
    ).toEqual([{ page: "sales", label: "Sales", key: "4" }]);
  });

  it("dims Back and Forward while the window has nowhere to go", () => {
    expect(bar().item("View", "Back").enabled).toBe(false);
    expect(bar().item("View", "Forward").enabled).toBe(false);
    expect(bar({ back: true }).item("View", "Back").enabled).toBe(true);
    expect(bar({ forward: true }).item("View", "Forward").enabled).toBe(true);
  });

  it("goes Back and Forward, folds the rail and searches through the window", () => {
    const { item, click, ports } = bar();
    expect(item("View", "Back").accelerator).toBe("CmdOrCtrl+[");
    expect(item("View", "Forward").accelerator).toBe("CmdOrCtrl+]");
    expect(item("View", "Toggle Sidebar").accelerator).toBe("Ctrl+Cmd+S");
    expect(item("Edit", "Search…")).toMatchObject({
      accelerator: "CmdOrCtrl+K",
      registerAccelerator: false,
    });
    for (const [menu, label] of [
      ["View", "Back"],
      ["View", "Forward"],
      ["View", "Toggle Sidebar"],
      ["Edit", "Search…"],
    ] as const)
      click(menu, label);
    expect(ports.command.mock.calls.flat()).toEqual(["back", "forward", "fold", "search"]);
  });

  it("opens What Atlas did with ⌥⌘I, which the window hears, the developer tools taking ⌥⌘J", () => {
    const { item, click, ports } = bar({ developer: true });
    expect(item("View", "Activity")).toMatchObject({
      accelerator: "Alt+CmdOrCtrl+I",
      registerAccelerator: false,
    });
    click("View", "Activity");
    expect(ports.open).toHaveBeenCalledWith("trail");
    const tools = bar({ developer: true })
      .menu("View")
      .find((each) => each.role === "toggleDevTools");
    expect(tools?.accelerator).toBe("Alt+CmdOrCtrl+J");
  });

  it("keeps Reload and the developer tools for developer mode", () => {
    const roles = (developer: boolean) =>
      bar({ developer })
        .menu("View")
        .map((each) => each.role);
    expect(roles(false)).not.toContain("reload");
    expect(roles(false)).not.toContain("toggleDevTools");
    expect(roles(true)).toEqual(expect.arrayContaining(["reload", "toggleDevTools"]));
  });

  it("leaves typing's own Undo while the window names nothing to undo", () => {
    expect(shown(bar().menu("Edit").slice(0, 2))).toEqual(["undo", "redo"]);
  });

  it("names what Undo and Redo would undo, and asks the window to", () => {
    const { item, click, ports } = bar({ undo: "Disconnect Gmail", redo: "Undo Merge" });
    expect(item("Edit", "Undo Disconnect Gmail").accelerator).toBe("CmdOrCtrl+Z");
    expect(item("Edit", "Redo Undo Merge").accelerator).toBe("Shift+CmdOrCtrl+Z");
    click("Edit", "Undo Disconnect Gmail");
    expect(ports.command).toHaveBeenCalledWith("undo");
    expect(
      bar({ undo: "Undo Disconnect Gmail" }).item("Edit", "Undo Disconnect Gmail"),
    ).toBeTruthy();
  });

  it("shows the tray's voice items under Atlas, then Connectors…", () => {
    const { menu, click, ports } = bar();
    expect(shown(menu("Voice"))).toEqual([
      "Start dictation (fn)",
      "Compose",
      "separator",
      "Connectors…",
    ]);
    click("Voice", "Connectors…");
    expect(ports.open).toHaveBeenCalledWith("connectors");
  });
});

describe("the Dock's badge", () => {
  it("counts what waits and clears at zero", () => {
    expect(dockBadge(3)).toBe("3");
    expect(dockBadge(0)).toBe("");
    expect(dockBadge(-1)).toBe("");
    expect(dockBadge("3")).toBe("");
    expect(dockBadge(1.5)).toBe("");
  });
});

describe("a right click in the main window", () => {
  const nowhere = {
    dictionarySuggestions: [],
    misspelledWord: "",
    isEditable: false,
    editFlags: {
      canUndo: false,
      canRedo: false,
      canCut: false,
      canCopy: false,
      canPaste: false,
      canDelete: false,
      canSelectAll: false,
      canEditRichly: false,
    },
    selectionText: "",
    linkURL: "",
  };
  const act = () => ({ replace: vi.fn(), learn: vi.fn(), copyLink: vi.fn() });

  it("offers nothing on an empty page", () => {
    expect(contextMenuTemplate(nowhere, act())).toEqual([]);
  });

  it("offers spelling, then the field's edit items, on a misspelt word", () => {
    const acts = act();
    const items = contextMenuTemplate(
      {
        ...nowhere,
        isEditable: true,
        misspelledWord: "teh",
        dictionarySuggestions: ["the", "tea"],
        editFlags: { ...nowhere.editFlags, canPaste: true },
      },
      acts,
    );
    expect(shown(items)).toEqual([
      "the",
      "tea",
      "Learn Spelling",
      "separator",
      "cut",
      "copy",
      "paste",
      "selectAll",
    ]);
    expect(items.find((each) => each.role === "paste")?.enabled).toBe(true);
    expect(items.find((each) => each.role === "cut")?.enabled).toBe(false);
    press(items[0]);
    press(items[2]);
    expect(acts.replace).toHaveBeenCalledWith("the");
    expect(acts.learn).toHaveBeenCalledWith("teh");
  });

  it("offers Copy on selected words and Copy Link on a web link, never another scheme", () => {
    const acts = act();
    const items = contextMenuTemplate(
      { ...nowhere, selectionText: "Acme", linkURL: "https://acme.com" },
      acts,
    );
    expect(shown(items)).toEqual(["copy", "separator", "Copy Link"]);
    press(items[2]);
    expect(acts.copyLink).toHaveBeenCalledWith("https://acme.com");
    expect(contextMenuTemplate({ ...nowhere, linkURL: "file:///etc/hosts" }, acts)).toEqual([]);
  });
});
