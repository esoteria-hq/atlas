// A Linux window carries no menu bar, nor does a user's Windows install, whose View menu would
// reload the page and open the developer tools.
// Electron gives every window File, Edit, View and Window menus unless the app says otherwise.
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

  it("is taken away on a user's Windows install, and with it Reload and the developer tools", () => {
    menu.set = [];
    startMenuBar(ports, "win32");
    expect(menu.set).toEqual([null]);
  });

  it("is left as Electron makes it on Windows in developer mode", () => {
    menu.set = [];
    startMenuBar({ ...ports, developer: () => true }, "win32");
    expect(menu.set).toEqual([]);
  });
});
