// The key Dictate is pressed on now, as the capsule's "Tap Alt Shift Space and speak" names it.
import { describe, expect, it } from "vitest";
import { HEALTHY, type KeysHealth, dictateKeysNow } from "../../src/shared/key-health";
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
