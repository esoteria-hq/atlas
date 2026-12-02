// Voice shortcut choices include native-only bindings and platform-correct physical key codes.
import { expect, it } from "vitest";
import {
  parseChord,
  helperChord,
  chordName,
  systemAccelerator,
  keyChoicesOf,
} from "../../src/shared/keys";

it("keeps modifier-only and mouse bindings distinct from ordinary chords", () => {
  const modifiers = parseChord({ kind: "modifiers", modifiers: ["option_left", "shift"] });
  expect(modifiers).toEqual({ kind: "modifiers", modifiers: ["option_left", "shift"] });
  if (!modifiers) throw new Error("binding missing");
  expect(chordName(modifiers)).toBe("L⌥⇧");
  expect(systemAccelerator({ chord: modifiers })).toBeNull();
  expect(parseChord({ kind: "mouse", button: 2, modifiers: [] })).toEqual({
    kind: "mouse",
    button: 2,
    modifiers: [],
  });
  expect(parseChord({ kind: "mouse", button: 0, modifiers: [] })).toBeNull();
});

it("maps saved physical keys to Windows virtual keys without changing Mac bindings", () => {
  const chord = { code: "KeyD", keycode: 2, modifiers: ["option"] } as const;
  expect(
    helperChord({ chord: { ...chord, modifiers: [...chord.modifiers] }, platform: "win32" }),
  ).toEqual({
    keycode: 68,
    scan_code: 32,
    extended: false,
    modifiers: ["option"],
  });
  expect(keyChoicesOf({}, "win32").compose).toEqual({
    code: "Space",
    keycode: 49,
    modifiers: ["option", "shift"],
  });
});

it("refuses bindings that can start both voice actions", async () => {
  const { refusal } = await import("../../src/shared/keys");
  expect(
    refusal({
      chord: { kind: "modifiers", modifiers: ["option"] },
      which: "dictate",
      other: {
        code: "Space",
        keycode: 49,
        modifiers: ["option"],
      },
    }),
  ).toContain("overlaps");
  expect(
    refusal({
      chord: { code: "KeyD", keycode: 2, modifiers: ["option_left"] },
      which: "dictate",
      other: {
        code: "KeyD",
        keycode: 2,
        modifiers: ["option"],
      },
    }),
  ).toContain("overlaps");
  expect(
    refusal({
      chord: { kind: "modifiers", modifiers: ["control_right"] },
      which: "compose",
      other: "fn",
      platform: "win32",
    }),
  ).toContain("overlaps");
});

it("refuses system navigation and Windows lock shortcuts", async () => {
  const { refusal } = await import("../../src/shared/keys");
  expect(
    refusal({
      chord: { code: "Tab", keycode: 48, modifiers: ["option"] },
      which: "dictate",
      other: "fn",
    }),
  ).toContain("Tab moves");
  expect(
    refusal({
      chord: { code: "KeyL", keycode: 37, modifiers: ["command"] },
      which: "compose",
      other: "fn",
      platform: "win32",
    }),
  ).toContain("Windows keeps");
});
