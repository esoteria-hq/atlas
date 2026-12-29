import { describe, expect, it } from "vitest";
import { KeyShortcut } from "../../src/main/key-shortcut";
import type { KeyEvent } from "../../src/main/helper/protocol";

class FakeShortcuts {
  readonly registered = new Map<string, () => void>();
  refuses = false;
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
});
