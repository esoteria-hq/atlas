// The rep's choice of keys on a Mac: chords read off a key press, named as macOS names them, and
// refused where macOS, typing or the other key would take them (old Atlas renderer/lib/
// shortcuts.ts, dictation-key.ts; old Atlas ADR-352, ADR-1349, ADR-1350).
import { describe, expect, it } from "vitest";
import {
  type Chord,
  DEFAULT_KEYS,
  accelerator,
  chordOf,
  chordName,
  unbound,
  dictateName,
  helperChord,
  keyNameFor,
  refusal,
} from "../../src/shared/keys";

const press = (code: string, mods: Partial<Record<"meta" | "alt" | "ctrl" | "shift", boolean>>) =>
  chordOf({
    code,
    metaKey: !!mods.meta,
    altKey: !!mods.alt,
    ctrlKey: !!mods.ctrl,
    shiftKey: !!mods.shift,
  });

const chord = (code: string, mods: Parameters<typeof press>[1]): Chord => {
  const read = press(code, mods);
  if (!read) throw new Error(`no chord for ${code}`);
  return read;
};

describe("a chord read off a press", () => {
  it("is the key by its place on the keyboard, with exactly the modifiers held", () => {
    expect(press("KeyD", { alt: true, shift: true })).toEqual({
      code: "KeyD",
      keycode: 2,
      modifiers: ["option", "shift"],
    });
    expect(press("Space", { alt: true })).toEqual(DEFAULT_KEYS.compose);
    // macOS skips keycode 10 (the ISO section key) between V and B.
    expect(
      [
        press("KeyV", { alt: true }),
        press("KeyB", { alt: true }),
        press("KeyT", { alt: true }),
      ].map((c) => c?.keycode),
    ).toEqual([9, 11, 17]);
  });

  it("is nothing for a modifier alone, Escape, or a key Atlas doesn't bind", () => {
    expect(press("AltLeft", { alt: true })).toBeNull();
    expect(press("Escape", {})).toBeNull();
    expect(press("NumpadEnter", { alt: true })).toBeNull();
  });
});

describe("a key Atlas doesn't bind", () => {
  it("is said in words, and a modifier alone says nothing yet", () => {
    expect(unbound("Tab")).toBe("Tab moves between windows and fields.");
    expect(unbound("NumpadEnter")).toBe(
      "Pick a supported keyboard shortcut or a middle/side mouse button.",
    );
    expect(unbound("AltLeft")).toBeNull();
    expect(unbound("MetaRight")).toBeNull();
  });
});

describe("a chord's names", () => {
  it("reads as macOS writes it: ⌃⌥⇧⌘ then the key", () => {
    expect(chordName(chord("KeyD", { meta: true, alt: true, ctrl: true, shift: true }))).toBe(
      "⌃⌥⇧⌘D",
    );
    expect(chordName(DEFAULT_KEYS.compose)).toBe("⌥Space");
    expect(chordName(chord("F6", {}))).toBe("F6");
    expect(dictateName(DEFAULT_KEYS.dictate)).toBe("fn");
    expect(dictateName(chord("Digit1", { ctrl: true }))).toBe("⌃1");
  });

  it("is an Electron accelerator for the system shortcut and a keycode for the helper", () => {
    const chosen = chord("KeyD", { meta: true, alt: true });
    expect(accelerator(chosen)).toBe("Alt+Command+D");
    expect(accelerator(DEFAULT_KEYS.compose)).toBe("Alt+Space");
    expect(helperChord({ chord: chosen })).toEqual({
      keycode: 2,
      modifiers: ["option", "command"],
    });
  });
});

describe("a chord refused", () => {
  const other = DEFAULT_KEYS.compose;

  it("when macOS keeps it for itself", () => {
    for (const taken of [
      chord("Space", { meta: true }),
      chord("Space", { ctrl: true }),
      chord("Space", { meta: true, alt: true }),
      chord("Digit4", { meta: true, shift: true }),
    ])
      expect(refusal({ chord: taken, which: "dictate", other: other })).toBe(
        "macOS keeps that combo for itself.",
      );
  });

  it("when typing would set it off, or it moves around and edits text", () => {
    expect(refusal({ chord: chord("KeyD", {}), which: "dictate", other: other })).toBe(
      "Pick an F-key alone, or hold ⌘, ⌃ or ⌥ with that key, so typing never sets it off.",
    );
    expect(refusal({ chord: chord("KeyD", { shift: true }), which: "dictate", other: other })).toBe(
      "Pick an F-key alone, or hold ⌘, ⌃ or ⌥ with that key, so typing never sets it off.",
    );
    expect(refusal({ chord: chord("KeyE", { ctrl: true }), which: "dictate", other: other })).toBe(
      "⌃E moves or edits text when you type.",
    );
    expect(
      refusal({
        chord: chord("KeyC", { meta: true }),
        which: "compose",
        other: DEFAULT_KEYS.dictate,
      }),
    ).toBe(
      "⌘ with a letter is a shortcut every app already uses (copy, paste, save…). Add ⌥, or pick another combo.",
    );
  });

  it("on Linux and Windows names the key as their keyboards print it", () => {
    for (const platform of ["linux", "win32"]) {
      expect(
        refusal({ chord: chord("KeyE", { ctrl: true }), which: "dictate", other, platform }),
      ).toBe("Ctrl+E moves or edits text when you type.");
    }
    // The key with the logo is Super on Linux, Win on Windows (where Win with a letter is the
    // system's own).
    expect(
      refusal({
        chord: chord("KeyC", { meta: true }),
        which: "compose",
        other: DEFAULT_KEYS.dictate,
        platform: "linux",
      }),
    ).toBe(
      "Super with a letter is a shortcut the system already uses. Add Alt, or pick another combo.",
    );
    for (const [platform, logo, held] of [
      ["linux", "Super", "Super"],
      ["win32", "Win", "Windows"],
    ] as const) {
      expect(
        refusal({
          chord: chord("KeyC", {}),
          which: "compose",
          other: DEFAULT_KEYS.dictate,
          platform,
        }),
      ).toBe(
        `Pick an F-key alone, or hold Ctrl, Alt or ${held} with that key, so typing never sets it off.`,
      );
      expect(keyNameFor({ key: chord("KeyK", { meta: true, alt: true }), platform })).toBe(
        `Alt+${logo}+K`,
      );
    }
  });

  it("when it is the other key", () => {
    expect(refusal({ chord: other, which: "dictate", other: other })).toBe(
      "That is the Talk to Atlas key (⌥Space).",
    );
    const dictate = chord("KeyD", { alt: true, shift: true });
    expect(refusal({ chord: dictate, which: "compose", other: dictate })).toBe(
      "That is the Dictate key (⌥⇧D).",
    );
  });

  it("never for a good one", () => {
    expect(
      refusal({ chord: chord("KeyD", { alt: true, shift: true }), which: "dictate", other: other }),
    ).toBeNull();
    expect(
      refusal({ chord: chord("F6", {}), which: "compose", other: DEFAULT_KEYS.dictate }),
    ).toBeNull();
    expect(
      refusal({
        chord: chord("KeyK", { meta: true, alt: true }),
        which: "compose",
        other: DEFAULT_KEYS.dictate,
      }),
    ).toBeNull();
  });
});
