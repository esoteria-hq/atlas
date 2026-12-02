import { describe, expect, it } from "vitest";
import { KeyShortcut, composeAccelerator, keyTaken } from "../../src/main/key-shortcut";
import type { KeyEvent } from "../../src/main/helper/protocol";

class FakeShortcuts {
  readonly registered = new Map<string, () => void>();
  refuses = false;
  /** Chords another app holds. */
  readonly taken = new Set<string>();
  register = (accelerator: string, callback: () => void): boolean => {
    if (this.refuses || this.taken.has(accelerator)) return false;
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

function shortcut(tapArmed: boolean, which: "compose" | "dictate" = "compose") {
  const shortcuts = new FakeShortcuts();
  const events: KeyEvent[] = [];
  let now = 0;
  const key = new KeyShortcut({
    key: which,
    shortcuts,
    accelerator: "Alt+Space",
    tapArmed: () => tapArmed,
    now: () => now,
    onKeyEvent: (event) => events.push(event),
  });
  return {
    key,
    shortcuts,
    events,
    at: (ms: number) => {
      now = ms;
    },
  };
}

describe("the Compose key's shortcut", () => {
  it("is ⌥Space on a Mac and Alt+Shift+Space on Windows, which opens every window's menu", () => {
    expect(composeAccelerator("darwin")).toBe("Alt+Space");
    expect(composeAccelerator("win32")).toBe("Alt+Shift+Space");
  });

  it("says by name when another app already has the key", () => {
    expect(keyTaken("Compose", "⌥Space")).toBe(
      "Another app uses ⌥Space, so Compose can't. Change that app's shortcut, or choose another key in Settings",
    );
  });

  it("only holds the key while the helper's tap hears it, so nothing is typed", () => {
    const { key, shortcuts, events } = shortcut(true);

    expect(key.register()).toBe(true);
    shortcuts.press("Alt+Space");

    expect([...shortcuts.registered.keys()]).toEqual(["Alt+Space"]);
    expect(events).toEqual([]);
  });

  it("is a tap at each press when the tap isn't armed, and a held-down repeat is not", () => {
    const { key, shortcuts, events, at } = shortcut(false);
    key.register();

    at(1_000);
    shortcuts.press("Alt+Space");
    at(1_200);
    shortcuts.press("Alt+Space");
    at(4_000);
    shortcuts.press("Alt+Space");

    expect(events).toEqual([
      { event: "compose.down" },
      { event: "compose.up", clean: true },
      { event: "compose.down" },
      { event: "compose.up", clean: true },
    ]);
  });

  it("says when another app already has the key, and lets it go when asked", () => {
    const taken = shortcut(true);
    taken.shortcuts.refuses = true;
    const held = shortcut(true);
    held.key.register();

    held.key.unregister();

    expect(taken.key.register()).toBe(false);
    expect(held.shortcuts.registered.size).toBe(0);
  });

  it("moves to a chord the rep chose, and keeps its key when another app holds the new one", () => {
    const { key, shortcuts } = shortcut(false);
    key.register();
    expect(key.rebind("Alt+Command+K")).toBe(true);
    expect([...shortcuts.registered.keys()]).toEqual(["Alt+Command+K"]);
    shortcuts.taken.add("Alt+Shift+D");
    expect(key.rebind("Alt+Shift+D")).toBe(false);
    expect([...shortcuts.registered.keys()]).toEqual(["Alt+Command+K"]);
  });

  it("holds a Dictate chord the same way, its presses Dictate's", () => {
    const { key, shortcuts, events } = shortcut(false, "dictate");
    key.register();
    shortcuts.press("Alt+Space");
    expect(events).toEqual([{ event: "dictate.down" }, { event: "dictate.up", clean: true }]);
  });
});
