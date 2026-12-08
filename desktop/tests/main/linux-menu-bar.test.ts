// A Linux window carries no menu bar. A user's Windows install keeps a menu with its zoom, close
// and full-screen keys but none of the View items that reload the page or open the developer tools.
// Electron gives every window File, Edit, View and Window menus unless the app says otherwise.
import type { MenuItemConstructorOptions } from "electron";
import { describe, expect, it, vi } from "vitest";

const menu = vi.hoisted(() => ({ set: [] as unknown[] }));

vi.mock("electron", () => ({
  app: {},
  ipcMain: {},
  clipboard: {},
  Menu: {
    setApplicationMenu: (given: unknown) => menu.set.push(given),
    buildFromTemplate: (template: MenuItemConstructorOptions[]) => ({ template }),
  },
}));

const { startMenuBar } = await import("../../src/main/app-menu");

const ports = {
  open: () => {},
  command: () => {},
  debugReport: () => {},
  developer: () => false,
  voice: () => [],
  onChange: () => () => {},
  fromMainWindow: () => true,
};

/** Every role in `items` and their submenus. */
function roles(items: readonly MenuItemConstructorOptions[]): string[] {
  return items.flatMap((item) => [
    ...(item.role ? [item.role] : []),
    ...(Array.isArray(item.submenu) ? roles(item.submenu) : []),
  ]);
}

describe("the menu bar off a Mac", () => {
  it("is taken away on Linux", () => {
    menu.set = [];
    startMenuBar(ports, "linux");
    expect(menu.set).toEqual([null]);
  });

  it("keeps zoom, close and full screen on a user's Windows install", () => {
    menu.set = [];
    startMenuBar(ports, "win32");
    const [installed] = menu.set as [{ template: MenuItemConstructorOptions[] }];
    expect(roles(installed.template)).toEqual(
      expect.arrayContaining(["zoomIn", "zoomOut", "resetZoom", "close", "togglefullscreen"]),
    );
  });

  it("has no Reload or developer tools on a user's Windows install", () => {
    menu.set = [];
    startMenuBar(ports, "win32");
    const [installed] = menu.set as [{ template: MenuItemConstructorOptions[] }];
    expect(roles(installed.template)).not.toEqual(
      expect.arrayContaining([
        expect.stringMatching(/^(reload|forceReload|toggleDevTools|viewMenu)$/),
      ]),
    );
  });

  it("is left as Electron makes it on Windows in developer mode", () => {
    menu.set = [];
    startMenuBar({ ...ports, developer: () => true }, "win32");
    expect(menu.set).toEqual([]);
  });
});
