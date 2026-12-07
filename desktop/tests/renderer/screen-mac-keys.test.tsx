// Take over from a Mac.
// The user's ⌘ shortcuts reach the cloud computer's Linux Chrome as Ctrl, and ⌘V types the Mac's
// clipboard text into it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { macKeysToCloud, PASTE_LIMIT } from "../../src/renderer/app/screen/mac-keys";

const XK_CONTROL_L = 0xffe3;
const XK_RETURN = 0xff0d;
const XK_TAB = 0xff09;
const XK_SHIFT_L = 0xffe1;
const XK_SHIFT_R = 0xffe2;
// noVNC sends a Mac's left Option as Mode_switch and its right one as ISO_Level3_Shift.
const XK_MODE_SWITCH = 0xff7e;
const XK_ISO_LEVEL3_SHIFT = 0xfe03;

type Sent = [keysym: number, code: string | null, down: boolean | undefined];

function setUp({ clipboard = "", takingInput = true } = {}) {
  const target = document.createElement("div");
  const canvas = document.createElement("canvas");
  target.append(canvas);
  document.body.append(target);
  const sent: Sent[] = [];
  const pastes: [typed: number, whole: number][] = [];
  const novncHeard: string[] = [];
  canvas.addEventListener("keydown", (event) => novncHeard.push(`down ${event.code}`));
  canvas.addEventListener("keyup", (event) => novncHeard.push(`up ${event.code}`));
  const stop = macKeysToCloud(target, {
    sendKey: (keysym, code, down) => sent.push([keysym, code, down]),
    readClipboard: () => Promise.resolve(clipboard),
    takingInput: () => takingInput,
    onPasted: (typed, whole) => pastes.push([typed, whole]),
  });
  const press = (init: KeyboardEventInit, type: "keydown" | "keyup" = "keydown") => {
    const event = new KeyboardEvent(type, { bubbles: true, cancelable: true, ...init });
    canvas.dispatchEvent(event);
    return event;
  };
  return { sent, pastes, novncHeard, press, stop };
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("⌘ shortcuts in Take over on a Mac", () => {
  it("⌘C reaches the cloud computer as Ctrl+C, and noVNC never sends ⌘ itself", () => {
    const { sent, novncHeard, press } = setUp();

    press({ key: "Meta", code: "MetaLeft", metaKey: true });
    const copy = press({ key: "c", code: "KeyC", metaKey: true });
    press({ key: "Meta", code: "MetaLeft" }, "keyup");

    expect(sent).toEqual([
      [XK_CONTROL_L, "ControlLeft", true],
      ["c".charCodeAt(0), "KeyC", undefined],
      [XK_CONTROL_L, "ControlLeft", false],
    ]);
    expect(novncHeard).toEqual([]);
    expect(copy.defaultPrevented).toBe(true);
  });

  it("⌘L, ⌘A, ⌘Z and ⌘X each become Ctrl with the same letter", () => {
    const { sent, press } = setUp();

    for (const letter of ["l", "a", "z", "x"]) {
      press({ key: letter, code: `Key${letter.toUpperCase()}`, metaKey: true });
    }

    expect(sent.filter(([keysym]) => keysym !== XK_CONTROL_L).map(([keysym]) => keysym)).toEqual(
      ["l", "a", "z", "x"].map((letter) => letter.charCodeAt(0)),
    );
  });

  it("goes by the key's place, so a shortcut works whatever the Mac's keyboard layout", () => {
    const { sent, press } = setUp();

    press({ key: "с", code: "KeyC", metaKey: true });

    expect(sent[1]).toEqual(["c".charCodeAt(0), "KeyC", undefined]);
  });

  it("leaves the Mac's own app keys (⌘Q, ⌘H, ⌘M, ⌘Tab) to the Mac", () => {
    const { sent, press } = setUp();

    const quit = press({ key: "q", code: "KeyQ", metaKey: true });
    press({ key: "h", code: "KeyH", metaKey: true });
    press({ key: "m", code: "KeyM", metaKey: true });
    press({ key: "Tab", code: "Tab", metaKey: true });

    expect(sent).toEqual([]);
    expect(quit.defaultPrevented).toBe(false);
  });

  it("keys without ⌘ go to noVNC as before", () => {
    const { sent, novncHeard, press } = setUp();

    press({ key: "c", code: "KeyC", ctrlKey: true });

    expect(sent).toEqual([]);
    expect(novncHeard).toEqual(["down KeyC"]);
  });

  it("does nothing while Atlas holds control", () => {
    const { sent, press } = setUp({ takingInput: false, clipboard: "secret" });

    press({ key: "c", code: "KeyC", metaKey: true });
    press({ key: "v", code: "KeyV", metaKey: true });

    expect(sent).toEqual([]);
  });

  it("stops listening once the view is closed", () => {
    const { sent, novncHeard, press, stop } = setUp();
    stop();

    press({ key: "c", code: "KeyC", metaKey: true });

    expect(sent).toEqual([]);
    expect(novncHeard).toEqual(["down KeyC"]);
  });
});

describe("⌘V in Take over on a Mac", () => {
  it("types the Mac's clipboard text into the cloud computer, key by key", async () => {
    const { sent, novncHeard, press } = setUp({ clipboard: "Ab é\n\t€" });

    const paste = press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(paste.defaultPrevented).toBe(true);
    expect(novncHeard).toEqual([]);
    expect(sent).toEqual([
      [0x41, null, undefined],
      [0x62, null, undefined],
      [0x20, null, undefined],
      [0xe9, null, undefined],
      [XK_RETURN, null, undefined],
      [XK_TAB, null, undefined],
      [0x01000000 + 0x20ac, null, undefined],
    ]);
  });

  it("⌘⇧V lets go of Shift on the cloud computer first, so capitals and symbols come out as copied", async () => {
    const { sent, press } = setUp({ clipboard: "aB!" });

    press({ key: "Shift", code: "ShiftLeft", shiftKey: true });
    press({ key: "V", code: "KeyV", metaKey: true, shiftKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    const typed = sent.findIndex(([keysym]) => keysym === 0x61);
    const released = sent.slice(0, typed);
    expect(released).toContainEqual([XK_SHIFT_L, "ShiftLeft", false]);
    expect(released).toContainEqual([XK_SHIFT_R, "ShiftRight", false]);
    expect(sent.slice(typed)).toEqual([
      [0x61, null, undefined],
      [0x42, null, undefined],
      [0x21, null, undefined],
    ]);
  });

  it("⌘⌥V lets go of Option first too", async () => {
    const { sent, press } = setUp({ clipboard: "a" });

    press({ key: "v", code: "KeyV", metaKey: true, altKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent.slice(0, -1)).toContainEqual([XK_MODE_SWITCH, "AltLeft", false]);
    expect(sent.slice(0, -1)).toContainEqual([XK_ISO_LEVEL3_SHIFT, "AltRight", false]);
    expect(sent.at(-1)).toEqual([0x61, null, undefined]);
  });

  it("types an accent the Mac copied as a separate mark as the one accented letter", async () => {
    // A name copied from Finder arrives decomposed: e and a combining acute.
    const { sent, press } = setUp({ clipboard: "Re\u0301sume\u0301" });

    press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent.map(([keysym]) => keysym)).toEqual([0x52, 0xe9, 0x73, 0x75, 0x6d, 0xe9]);
  });

  it("types a very long clipboard only up to its limit, and says the rest wasn't pasted", async () => {
    const whole = "x".repeat(PASTE_LIMIT + 500);
    const { sent, pastes, press } = setUp({ clipboard: whole });

    press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent).toHaveLength(PASTE_LIMIT);
    expect(pastes).toEqual([[PASTE_LIMIT, PASTE_LIMIT + 500]]);
    expect(PASTE_LIMIT).toBeGreaterThanOrEqual(1_000);
  });

  it("types the whole clipboard when it fits, and says so", async () => {
    const { sent, pastes, press } = setUp({ clipboard: "x".repeat(PASTE_LIMIT) });

    press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent).toHaveLength(PASTE_LIMIT);
    expect(pastes).toEqual([[PASTE_LIMIT, PASTE_LIMIT]]);
  });

  it("sends a Windows line ending as one Return", async () => {
    const { sent, press } = setUp({ clipboard: "a\r\nb" });

    press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent.map(([keysym]) => keysym)).toEqual([0x61, XK_RETURN, 0x62]);
  });

  it("types nothing when control went back to Atlas before the clipboard was read", async () => {
    let taking = true;
    const target = document.createElement("div");
    document.body.append(target);
    const sent: Sent[] = [];
    macKeysToCloud(target, {
      sendKey: (keysym, code, down) => sent.push([keysym, code, down]),
      readClipboard: () => {
        taking = false;
        return Promise.resolve("code 1234");
      },
      takingInput: () => taking,
    });

    target.dispatchEvent(
      new KeyboardEvent("keydown", { key: "v", code: "KeyV", metaKey: true, bubbles: true }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(sent).toEqual([]);
  });

  it("writes nothing of a paste to the log, the desktop's console included", async () => {
    const levels = ["log", "info", "warn", "error", "debug"] as const;
    const spies = levels.map((level) => vi.spyOn(console, level).mockImplementation(() => {}));
    const { sent, press } = setUp({ clipboard: "my password 1234" });

    press({ key: "v", code: "KeyV", metaKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));

    const logged = spies.flatMap((spy) => spy.mock.calls);
    for (const spy of spies) spy.mockRestore();
    expect(sent).toHaveLength("my password 1234".length);
    expect(logged).toEqual([]);
  });
});
