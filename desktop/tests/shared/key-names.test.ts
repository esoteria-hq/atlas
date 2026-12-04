// A key reads the way this computer's keyboard prints it: a Mac's glyphs on a Mac, the PC's words
// (Ctrl, Alt, Win) on Windows and on Linux, which has PC keyboards too.
import { describe, expect, it } from "vitest";
import { pasteKeyFor } from "../../src/main/dictate/deliver";
import { DEFAULT_KEYS, keyHintOf, keyNameFor, refusal } from "../../src/shared/keys";

const optionSpace = DEFAULT_KEYS.compose;
const controlOptionK = {
  code: "KeyK",
  keycode: 40,
  modifiers: ["control" as const, "option" as const],
};

describe("key names", () => {
  it("a Mac draws its glyphs and fn", () => {
    expect(keyNameFor({ key: optionSpace, platform: "darwin" })).toBe("⌥Space");
    expect(keyNameFor({ key: "fn", platform: "darwin" })).toBe("fn");
    expect(keyHintOf(DEFAULT_KEYS, "compose", "darwin").caps).toEqual(["⌥", "Space"]);
    expect(pasteKeyFor("darwin")).toBe("⌘V");
  });

  it("Linux names every key as Windows does", () => {
    for (const platform of ["win32", "linux"]) {
      expect(keyNameFor({ key: optionSpace, platform })).toBe("Alt+Space");
      expect(keyNameFor({ key: controlOptionK, platform })).toBe("Ctrl+Alt+K");
      expect(keyHintOf(DEFAULT_KEYS, "compose", platform).caps).toEqual(["Alt", "Space"]);
      expect(pasteKeyFor(platform)).toBe("Ctrl+V");
    }
  });

  it("Dictate's fn is Right Ctrl on Windows and, never heard on Linux, Alt+Shift+Space there", () => {
    expect(keyNameFor({ key: "fn", platform: "win32" })).toBe("Right Ctrl");
    expect(keyHintOf(DEFAULT_KEYS, "dictate", "win32")).toEqual({
      how: "Hold",
      caps: ["Right Ctrl"],
    });
    expect(keyNameFor({ key: "fn", platform: "linux" })).toBe("Alt+Shift+Space");
    expect(keyHintOf(DEFAULT_KEYS, "dictate", "linux")).toEqual({
      how: "Tap",
      caps: ["Alt", "Shift", "Space"],
    });
  });

  it("no key is held on Linux, where only the system's shortcuts hear it", () => {
    expect(keyHintOf(DEFAULT_KEYS, "compose", "linux").how).toBe("Tap");
    expect(keyHintOf(DEFAULT_KEYS, "compose", "win32").how).toBe("Hold");
    expect(keyHintOf(DEFAULT_KEYS, "compose", "darwin").how).toBe("Hold");
  });

  it("a chord typing would set off is refused in the keyboard's own words", () => {
    const plain = { code: "KeyK", keycode: 40, modifiers: [] };
    const says = (platform: string) =>
      refusal({ chord: plain, which: "compose", other: "fn", platform });
    expect(says("darwin")).toBe(
      "Pick an F-key alone, or hold ⌘, ⌃ or ⌥ with that key, so typing never sets it off.",
    );
    // The key with the logo as each calls it: Super on Linux, Windows on Windows.
    expect(says("linux")).toContain("hold Ctrl, Alt or Super");
    expect(says("win32")).toContain("hold Ctrl, Alt or Windows");
  });
});
