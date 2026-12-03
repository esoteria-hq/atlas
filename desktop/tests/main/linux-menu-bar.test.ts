// A Linux window carries no menu bar: Electron gives every window its own File, Edit, View and
// Window menus unless the app says otherwise, and the Mac's menu bar is the Mac's alone. Windows
// keeps the menus it has.
import { describe, expect, it, vi } from "vitest";

const menu = vi.hoisted(() => ({ set: [] as unknown[] }));

vi.mock("electron", () => ({
  app: {},
  ipcMain: {},
  clipboard: {},
  Menu: { setApplicationMenu: (given: unknown) => menu.set.push(given) },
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

describe("the menu bar off a Mac", () => {
  it("is taken away on Linux", () => {
    menu.set = [];
    startMenuBar(ports, "linux");
    expect(menu.set).toEqual([null]);
  });

  it("is left as it is on Windows", () => {
    menu.set = [];
    startMenuBar(ports, "win32");
    expect(menu.set).toEqual([]);
  });
});
