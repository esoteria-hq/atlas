// The Mac's menu bar, the Dock's badge and the main window's right click, as templates: what each
// says and which keys it shows, for the state given.
import type { MenuItemConstructorOptions } from "electron";
import { describe, expect, it, vi } from "vitest";
import {
  type AppMenuPorts,
  type AppMenuState,
  appMenuTemplate,
  dockBadge,
  goItems,
} from "../../src/main/app-menu";
import { FIXED_GO, type GoItem } from "../../src/preload/bridge";
import { contextMenuTemplate } from "../../src/main/context-menu";

vi.mock("electron", () => ({ app: {}, ipcMain: {}, Menu: {}, clipboard: {} }));

/** The Go list the window gives (renderer/app/shell/nav.ts `GO_MENU`): all five areas are drawn
 * (R208). */
const GO: GoItem[] = [
  { page: "home", label: "Home", key: "1" },
  { page: "approvals", label: "Needs you", key: "2" },
  { page: "make", label: "Make", key: "3" },
  { page: "sales", label: "Sales", key: "4" },
  { page: "marketing", label: "Marketing", key: "5" },
  { page: "finance", label: "Finance", key: "6" },
  { page: "operations", label: "Operations", key: "7" },
  { page: "calendar", label: "Calendar", key: "8" },
  { page: "rolodex", label: "Rolodex", key: "9" },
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

/** Clicks a menu item the way the menu bar does, failing plainly when it isn't there. */
function press(item: MenuItemConstructorOptions | undefined) {
  if (typeof item?.click !== "function") throw new Error("no such menu item, or it does nothing");
  (item.click as () => void)();
}

const shown = (items: MenuItemConstructorOptions[]) =>
  items.map((each) => each.label ?? each.role ?? each.type);

describe("the menu bar", () => {
  it("runs App, Edit, View, Atlas, Window, Help, in the order macOS expects", () => {
    expect(shown(bar().menus)).toEqual(["appMenu", "Edit", "View", "Voice", "windowMenu", "help"]);
  });

  it("saves a debug report from Help", () => {
    const { menu, item, click, ports } = bar();
    expect(shown(menu("help"))).toEqual(["Save a debug report…"]);
    expect(item("help", "Save a debug report…").id).toBe("help-debug-report");

    click("help", "Save a debug report…");

    expect(ports.debugReport).toHaveBeenCalledTimes(1);
  });

  it("opens Settings from the app menu with ⌘,", () => {
    const { menu, item, click, ports } = bar();
    expect(shown(menu("appMenu"))).toEqual([
      "about",
      "separator",
      "Settings…",
      "separator",
      "services",
      "separator",
      "hide",
      "hideOthers",
      "unhide",
      "separator",
      "quit",
    ]);
    expect(item("appMenu", "Settings…").accelerator).toBe("CmdOrCtrl+,");
    click("appMenu", "Settings…");
    expect(ports.open).toHaveBeenCalledWith("settings");
  });

  it("goes to the rail's pages with the keys the window gave, which never move (S3)", () => {
    const { menu, ports } = bar();
    const pages = menu("View").slice(0, 10);
    expect(pages.map((each) => [each.label, each.accelerator])).toEqual([
      ["Home", "CmdOrCtrl+1"],
      ["Needs you", "CmdOrCtrl+2"],
      ["Make", "CmdOrCtrl+3"],
      ["Sales", "CmdOrCtrl+4"],
      ["Marketing", "CmdOrCtrl+5"],
      ["Finance", "CmdOrCtrl+6"],
      ["Operations", "CmdOrCtrl+7"],
      ["Calendar", "CmdOrCtrl+8"],
      ["Rolodex", "CmdOrCtrl+9"],
      ["Routines", "CmdOrCtrl+0"],
    ]);
    // A key whose page the window did not give has no item, so it does nothing.
    const keys = bar({ go: GO.filter((g) => g.page !== "marketing") })
      .menu("View")
      .map((each) => each.accelerator);
    expect(keys).not.toContain("CmdOrCtrl+5");
    press(pages[3]);
    expect(ports.open).toHaveBeenCalledWith("sales");
  });

  it("holds Home, Needs you, Calendar, Rolodex and Routines before the window gives its list (R199)", () => {
    const { menu, ports } = bar({ go: FIXED_GO });
    const pages = menu("View").slice(0, 5);
    expect(pages.map((each) => [each.label, each.accelerator])).toEqual([
      ["Home", "CmdOrCtrl+1"],
      ["Needs you", "CmdOrCtrl+2"],
      ["Calendar", "CmdOrCtrl+8"],
      ["Rolodex", "CmdOrCtrl+9"],
      ["Routines", "CmdOrCtrl+0"],
    ]);
    const keys = menu("View").map((each) => each.accelerator);
    for (const key of ["3", "4", "5", "6", "7"]) expect(keys).not.toContain(`CmdOrCtrl+${key}`);
    press(pages[0]);
    expect(ports.open).toHaveBeenCalledWith("home");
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

  it("names every item that navigates by id, and each id's click goes there (R68)", () => {
    const { menus, ports } = bar({ back: true, forward: true });
    const byId = new Map<string, MenuItemConstructorOptions>();
    const walk = (items: MenuItemConstructorOptions[]) => {
      for (const each of items) {
        if (each.id) byId.set(each.id, each);
        if (Array.isArray(each.submenu)) walk(each.submenu as MenuItemConstructorOptions[]);
      }
    };
    walk(menus);
    const opens: [string, string][] = [
      ["view-home", "home"],
      ["view-needs", "approvals"],
      ["view-make", "make"],
      ["view-sales", "sales"],
      ["view-finance", "finance"],
      ["view-calendar", "calendar"],
      ["view-rolodex", "rolodex"],
      ["view-routines", "routines"],
      ["view-documents", "documents"],
      ["app-settings", "settings"],
    ];
    for (const [id, page] of opens) {
      press(byId.get(id));
      expect(ports.open).toHaveBeenLastCalledWith(page);
    }
    press(byId.get("nav-back"));
    press(byId.get("nav-forward"));
    expect(ports.command.mock.calls.flat()).toEqual(["back", "forward"]);
  });

  it("dims Back and Forward while the window has nowhere to go (R68)", () => {
    expect(bar().item("View", "Back").enabled).toBe(false);
    expect(bar().item("View", "Forward").enabled).toBe(false);
    expect(bar({ back: true }).item("View", "Back").enabled).toBe(true);
    expect(bar({ forward: true }).item("View", "Forward").enabled).toBe(true);
  });

  it("lists Documents after Routines, with no key (R45)", () => {
    const { menu, item, click, ports } = bar();
    const labels = shown(menu("View"));
    expect(labels.indexOf("Documents")).toBe(labels.indexOf("Routines") + 1);
    expect(item("View", "Documents").accelerator).toBeUndefined();
    click("View", "Documents");
    expect(ports.open).toHaveBeenCalledWith("documents");
  });

  it("goes Back and Forward, folds the rail and searches through the window", () => {
    const { item, click, ports } = bar();
    expect(item("View", "Back").accelerator).toBe("CmdOrCtrl+[");
    expect(item("View", "Forward").accelerator).toBe("CmdOrCtrl+]");
    expect(item("View", "Toggle Sidebar").accelerator).toBe("Ctrl+Cmd+S");
    // The window hears ⌘K itself: the menu shows the key and never takes it.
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
    expect(item("View", "What Atlas did")).toMatchObject({
      accelerator: "Alt+CmdOrCtrl+I",
      registerAccelerator: false,
    });
    click("View", "What Atlas did");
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
