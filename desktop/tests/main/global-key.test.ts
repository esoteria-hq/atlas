import { describe, expect, it } from "vitest";
import type { Menu } from "electron";
import { GlobalKey } from "../../src/main/global-key";
import { borrowKeys, quietWhileOpen } from "../../src/main/menu-quiet";

class FakeShortcuts {
  readonly registered = new Map<string, () => void>();
  register = (accelerator: string, callback: () => void): boolean => {
    this.registered.set(accelerator, callback);
    return true;
  };
  unregister = (accelerator: string): void => {
    this.registered.delete(accelerator);
  };
  press(accelerator: string): void {
    this.registered.get(accelerator)?.();
  }
}

describe("a key taken from other apps by more than one part of Atlas", () => {
  it("goes to the latest that armed it, back to the earlier when that one lets go, and is given back to the apps when none holds it", () => {
    const shortcuts = new FakeShortcuts();
    const escape = new GlobalKey("Escape", shortcuts);
    const compose = escape.port();
    const dictate = escape.port();
    const pressed: string[] = [];

    compose.arm(() => pressed.push("compose"));
    dictate.arm(() => pressed.push("dictate"));
    shortcuts.press("Escape");
    dictate.disarm();
    shortcuts.press("Escape");
    compose.disarm();

    expect(pressed).toEqual(["dictate", "compose"]);
    expect(shortcuts.registered.has("Escape")).toBe(false);
  });

  it("arming again replaces that part's own handler", () => {
    const shortcuts = new FakeShortcuts();
    const escape = new GlobalKey("Escape", shortcuts);
    const compose = escape.port();
    const pressed: string[] = [];

    compose.arm(() => pressed.push("working"));
    compose.arm(() => pressed.push("answer"));
    shortcuts.press("Escape");

    expect(pressed).toEqual(["answer"]);
  });

  it("goes back to the apps while a menu is open, and is taken again when every menu has closed", () => {
    const shortcuts = new FakeShortcuts();
    const escape = new GlobalKey("Escape", shortcuts);
    const dictate = escape.port();
    const pressed: string[] = [];

    dictate.arm(() => pressed.push("dictate"));
    escape.suspend();
    expect(shortcuts.registered.has("Escape")).toBe(false);
    // Letting go while a menu is open: nothing to unregister, nothing taken back afterwards.
    dictate.disarm();
    escape.resume();
    expect(shortcuts.registered.has("Escape")).toBe(false);

    dictate.arm(() => pressed.push("dictate"));
    escape.suspend();
    escape.resume();
    shortcuts.press("Escape");
    expect(pressed).toEqual(["dictate"]);
  });
});

/** A native menu as far as quietWhileOpen uses it: its open and close, and its submenus. */
class FakeMenu {
  private readonly listeners = new Map<string, () => void>();
  constructor(readonly items: { submenu?: FakeMenu }[] = []) {}
  on(event: string, listener: () => void): this {
    this.listeners.set(event, listener);
    return this;
  }
  emit(event: "menu-will-show" | "menu-will-close"): void {
    this.listeners.get(event)?.();
  }
}

describe("Atlas's menus while the keys it borrows are held", () => {
  it("give them back once while a menu and its submenu are open (live-test-fixes 19)", () => {
    const shortcuts = new FakeShortcuts();
    const escape = new GlobalKey("Escape", shortcuts);
    borrowKeys(escape);
    escape.port().arm(() => undefined);
    const voice = new FakeMenu();
    const bar = new FakeMenu([{ submenu: voice }]);
    quietWhileOpen(bar as unknown as Menu);

    bar.emit("menu-will-show");
    voice.emit("menu-will-show");
    expect(shortcuts.registered.has("Escape")).toBe(false);
    voice.emit("menu-will-close");
    expect(shortcuts.registered.has("Escape")).toBe(false);
    bar.emit("menu-will-close");
    expect(shortcuts.registered.has("Escape")).toBe(true);
  });
});
