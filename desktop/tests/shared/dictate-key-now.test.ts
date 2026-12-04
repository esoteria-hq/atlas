// The key Dictate is pressed on now, as the capsule's "Tap Alt Shift Space and speak" names it,
// and as Settings, the tray and the window's notices name it.
import { describe, expect, it } from "vitest";
import {
  HEALTHY,
  type KeysHealth,
  backupLine,
  dictateKeyWord,
  dictateKeysNow,
} from "../../src/shared/key-health";
import { type Chord, DEFAULT_KEYS, keyHintOf } from "../../src/shared/keys";

const backup: Chord = { code: "Space", keycode: 49, modifiers: ["option", "shift"] };
const altShiftD: Chord = { code: "KeyD", keycode: 2, modifiers: ["option", "shift"] };
const noHelper: KeysHealth = { ...HEALTHY, trouble: "helper_missing", backup };

describe("the key Dictate is pressed on now", () => {
  it("on Linux, which has no helper, is the backup chord main holds, tapped", () => {
    const now = dictateKeysNow(DEFAULT_KEYS, noHelper, "linux");
    expect(now && keyHintOf(now, "dictate", "linux")).toEqual({
      how: "Tap",
      caps: ["Alt", "Shift", "Space"],
    });
  });

  it("on Linux, before main holds a backup, is none", () => {
    expect(dictateKeysNow(DEFAULT_KEYS, { ...noHelper, backup: null }, "linux")).toBeNull();
  });

  it("on Linux, a chord the user chose stays theirs", () => {
    const chosen = { ...DEFAULT_KEYS, dictate: altShiftD };
    expect(dictateKeysNow(chosen, noHelper, "linux")).toEqual(chosen);
  });

  it("on a Mac and Windows is the chosen key, as before", () => {
    for (const platform of ["darwin", "win32"]) {
      const now = dictateKeysNow(DEFAULT_KEYS, noHelper, platform);
      expect(now && keyHintOf(now, "dictate", platform).how).toBe("Hold");
      expect(now).toEqual(DEFAULT_KEYS);
    }
  });
});

describe("Dictate's key as the words name it", () => {
  const ctrlShiftSpace: Chord = { code: "Space", keycode: 49, modifiers: ["control", "shift"] };
  const words = { dictate: "Ctrl+Shift+Space", compose: "Alt+Space", platform: "linux" };

  it("on Linux is the backup main holds: Ctrl+Shift+Space while another app has Alt+Shift+Space", () => {
    const health = { ...noHelper, backup: ctrlShiftSpace };
    expect(dictateKeyWord(DEFAULT_KEYS, health, "linux")).toBe("Ctrl+Shift+Space");
    expect(backupLine(health, words)).toBe(
      "Another app uses Alt+Shift+Space, so Dictate is on Ctrl+Shift+Space.",
    );
  });

  it("on Linux, on Alt+Shift+Space as it ships, says no more", () => {
    expect(dictateKeyWord(DEFAULT_KEYS, noHelper, "linux")).toBe("Alt+Shift+Space");
    expect(backupLine(noHelper, { ...words, dictate: "Alt+Shift+Space" })).toBeNull();
  });

  it("on Linux with no backup held is the key chosen, Alt+Shift+Space", () => {
    expect(dictateKeyWord(DEFAULT_KEYS, { ...noHelper, backup: null }, "linux")).toBe(
      "Alt+Shift+Space",
    );
  });

  it("on a Mac and Windows is the chosen key, whatever backup is held", () => {
    const health = { ...noHelper, backup: ctrlShiftSpace };
    expect(dictateKeyWord(DEFAULT_KEYS, health, "darwin")).toBe("fn");
    expect(dictateKeyWord(DEFAULT_KEYS, health, "win32")).toBe("Right Ctrl");
  });
});
