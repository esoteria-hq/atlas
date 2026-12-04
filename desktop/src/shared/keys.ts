// Voice shortcut choices, validation, physical key mappings and platform names shared by both processes.
import { WINDOWS_SCAN, windowsKey, extendedKey } from "./key-codes";
import { isRecord } from "./narrow";

export type ModifierGroup = "control" | "option" | "shift" | "command";
export type Modifier = ModifierGroup | `${ModifierGroup}_left` | `${ModifierGroup}_right`;
export type Chord =
  | KeyChord
  | { kind: "modifiers"; modifiers: Modifier[] }
  | { kind: "mouse"; button: 2 | 3 | 4 | 5 | 6 | 7; modifiers: Modifier[] };

export interface KeyChord {
  kind?: "key";
  /** `KeyboardEvent.code`: the key's place, whatever the layout types there. */
  code: string;
  /** macOS's virtual keycode for that place, as the helper's tap hears it. */
  keycode: number;
  /** In macOS's order: ⌃⌥⇧⌘. */
  modifiers: Modifier[];
}

/** Dictate's key: fn, or a chord for a keyboard whose fn never reaches macOS. */
export type DictateKey = "fn" | Chord;

/** Whether keys are named as a PC keyboard prints them (Ctrl, Alt, Win) rather than in a Mac's
 * glyphs: on Windows, and on Linux, whose keyboards are PC keyboards too. */
export const pcKeyNames = (platform: string): boolean =>
  platform === "win32" || platform === "linux";

/** The key with the logo on a PC keyboard (a Mac's ⌘), as each system calls it: Super on Linux,
 * Win on Windows. */
const logoKey = (platform: string): string => (platform === "linux" ? "Super" : "Win");

/** Whether a voice key can be held here. Not on Linux: with no helper
 * (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md) only the system's shortcuts hear a key,
 * each press a tap (main/key-shortcut.ts). */
export const keysHold = (platform: string): boolean => platform !== "linux";

/** The chord Dictate's fn stands for where fn is never heard (Linux): the first backup chord main
 * holds for it (`BACKUP_DICTATE` in key-health.ts). */
export const FN_STAND_IN: Chord = { code: "Space", keycode: 49, modifiers: ["option", "shift"] };

/** A key as a hint draws it (the renderer's composeKeyOf, for main's own words, P11): Hold or
 * Tap, and one keycap a key. */
export function keyHintOf(
  choices: KeyChoices,
  which: KeyName,
  platform: string,
): { how: "Hold" | "Tap"; caps: string[] } {
  const key = keyOf(choices, which);
  const caps =
    key === "fn" || pcKeyNames(platform)
      ? keyNameFor({ key, platform }).split("+")
      : chordCaps(key);
  return {
    how: modeOf(choices, which) === "tap" || !keysHold(platform) ? "Tap" : "Hold",
    caps,
  };
}

/** Whether a press of `key` shows the capsule's bead the moment it goes down (FIX-SPEC-PILL P2): only
 * a chord with a key that isn't a modifier (⌥Space). A modifier-only or mouse binding, and fn, are
 * pressed with other keys all day, so they show nothing until the press begins. */
export const beadAtKeyDown = (key: DictateKey): boolean =>
  key !== "fn" && (key.kind === undefined || key.kind === "key");

/** Hold: held is push-to-talk and a quick tap starts hands-free. Tap: every press toggles. */
export type KeyMode = "hold" | "tap";

export interface KeyChoices {
  dictate: DictateKey;
  compose: Chord;
  dictateMode: KeyMode;
  composeMode: KeyMode;
}

export type KeyName = "dictate" | "compose";

/** Each key's own part of the choices, so a caller names the key rather than its fields. */
export const keyOf = (choices: KeyChoices, which: KeyName): DictateKey =>
  which === "dictate" ? choices.dictate : choices.compose;
export const modeOf = (choices: KeyChoices, which: KeyName): KeyMode =>
  which === "dictate" ? choices.dictateMode : choices.composeMode;
/** The choices with `which` on `key`; Compose is never fn. */
export const withKey = (choices: KeyChoices, which: KeyName, key: DictateKey): KeyChoices =>
  which === "dictate"
    ? { ...choices, dictate: key }
    : { ...choices, compose: key === "fn" ? choices.compose : key };
export const withMode = (choices: KeyChoices, which: KeyName, mode: KeyMode): KeyChoices =>
  which === "dictate" ? { ...choices, dictateMode: mode } : { ...choices, composeMode: mode };

export const DEFAULT_KEYS: KeyChoices = {
  dictate: "fn",
  compose: { code: "Space", keycode: 49, modifiers: ["option"] },
  dictateMode: "hold",
  composeMode: "hold",
};

export const defaultKeys = (platform: string): KeyChoices =>
  platform === "win32"
    ? {
        ...DEFAULT_KEYS,
        compose: { code: "Space", keycode: 49, modifiers: ["option", "shift"] },
      }
    : DEFAULT_KEYS;

const GROUPS: ModifierGroup[] = ["control", "option", "shift", "command"];
const MODIFIER_ORDER: Modifier[] = GROUPS.flatMap((group): Modifier[] => [
  group,
  `${group}_left`,
  `${group}_right`,
]);
const GLYPH: Record<ModifierGroup, string> = {
  control: "⌃",
  option: "⌥",
  shift: "⇧",
  command: "⌘",
};
const ACCELERATOR: Record<ModifierGroup, string> = {
  control: "Control",
  option: "Alt",
  shift: "Shift",
  command: "Command",
};

const LETTERS = "ASDFHGZXCVBQWERYT";
// kVK_ANSI_* by KeyboardEvent.code; F-keys from Events.h.
const KEYCODES: Record<string, number> = {
  ...Object.fromEntries([...LETTERS].map((letter, at) => [`Key${letter}`, at < 10 ? at : at + 1])),
  KeyO: 31,
  KeyU: 32,
  KeyI: 34,
  KeyP: 35,
  KeyL: 37,
  KeyJ: 38,
  KeyK: 40,
  KeyN: 45,
  KeyM: 46,
  Digit1: 18,
  Digit2: 19,
  Digit3: 20,
  Digit4: 21,
  Digit6: 22,
  Digit5: 23,
  Digit9: 25,
  Digit7: 26,
  Digit8: 28,
  Digit0: 29,
  Space: 49,
  Minus: 27,
  Equal: 24,
  BracketLeft: 33,
  BracketRight: 30,
  Backslash: 42,
  Semicolon: 41,
  Quote: 39,
  Backquote: 50,
  Comma: 43,
  Period: 47,
  Slash: 44,
  IntlBackslash: 10,
  ArrowLeft: 123,
  ArrowRight: 124,
  ArrowDown: 125,
  ArrowUp: 126,
  Home: 115,
  End: 119,
  PageUp: 116,
  PageDown: 121,
  Insert: 114,
  Delete: 117,
  Backspace: 51,
  Enter: 36,
  Tab: 48,
  F1: 122,
  F2: 120,
  F3: 99,
  F4: 118,
  F5: 96,
  F6: 97,
  F7: 98,
  F8: 100,
  F9: 101,
  F10: 109,
  F11: 103,
  F12: 111,
  F13: 105,
  F14: 107,
  F15: 113,
  F16: 106,
  F17: 64,
  F18: 79,
  F19: 80,
  F20: 90,
};

/** A chord as kept (`{code, keycode, modifiers}`), or null for anything else. */
export function parseChord(value: unknown): Chord | null {
  if (!isRecord(value)) return null;
  const { code, keycode, modifiers } = value;
  if (!Array.isArray(modifiers)) return null;
  const held = new Set<unknown>(modifiers);
  if ([...held].some((each) => !MODIFIER_ORDER.some((modifier) => modifier === each))) return null;
  const ordered = MODIFIER_ORDER.filter((each) => held.has(each));
  if (
    GROUPS.some(
      (group) => held.has(group) && (held.has(`${group}_left`) || held.has(`${group}_right`)),
    )
  )
    return null;
  if (value.kind === "modifiers")
    return ordered.length ? { kind: "modifiers", modifiers: ordered } : null;
  if (value.kind === "mouse") {
    const button = value.button;
    return button === 2 ||
      button === 3 ||
      button === 4 ||
      button === 5 ||
      button === 6 ||
      button === 7
      ? { kind: "mouse", button, modifiers: ordered }
      : null;
  }
  if (value.kind !== undefined && value.kind !== "key") return null;
  if (typeof code !== "string" || KEYCODES[code] === undefined || KEYCODES[code] !== keycode)
    return null;
  return { code, keycode, modifiers: ordered };
}

const keptMode = (value: unknown, otherwise: KeyMode): KeyMode =>
  value === "hold" || value === "tap" ? value : otherwise;

/** Choices as kept (`dictate`, `compose`, `dictate_mode`, `compose_mode`); a part it can't read
 * is the default. */
export function keyChoicesOf(value: unknown, platform = "darwin"): KeyChoices {
  const kept = isRecord(value) ? value : {};
  const dictate = kept["dictate"] === "fn" ? "fn" : parseChord(kept["dictate"]);
  return {
    dictate: dictate ?? DEFAULT_KEYS.dictate,
    compose: parseChord(kept["compose"]) ?? defaultKeys(platform).compose,
    dictateMode: keptMode(kept["dictate_mode"], DEFAULT_KEYS.dictateMode),
    composeMode: keptMode(kept["compose_mode"], DEFAULT_KEYS.composeMode),
  };
}

/** The choices as kept, for `keyChoicesOf`: on disk, and between main and its windows. */
export const keptKeyChoices = (choices: KeyChoices) => ({
  dictate: choices.dictate,
  compose: choices.compose,
  dictate_mode: choices.dictateMode,
  compose_mode: choices.composeMode,
});

/** A key going down and the modifiers held with it, as a keyboard event says them. */
export interface KeyStroke {
  code: string;
  metaKey: boolean;
  altKey: boolean;
  ctrlKey: boolean;
  shiftKey: boolean;
}

/** The chord a key stroke makes; null for a modifier alone, Escape, or a key Atlas doesn't bind. */
export function chordOf(stroke: KeyStroke): KeyChord | null {
  const keycode = KEYCODES[stroke.code];
  if (keycode === undefined) return null;
  return { code: stroke.code, keycode, modifiers: heldModifiers(stroke) };
}

/** The modifiers a stroke holds, in macOS's order. */
export function heldModifiers(stroke: Omit<KeyStroke, "code">): Modifier[] {
  const held: Record<ModifierGroup, boolean> = {
    control: stroke.ctrlKey,
    option: stroke.altKey,
    shift: stroke.shiftKey,
    command: stroke.metaKey,
  };
  return GROUPS.filter((each) => held[each]);
}

/** "⌃⌥". */
export const modifierNames = (modifiers: Modifier[]): string =>
  modifiers
    .map((each) => {
      const group = GROUPS.find((name) => each === name || each.startsWith(`${name}_`));
      return (
        (each.endsWith("_left") ? "L" : each.endsWith("_right") ? "R" : "") +
        (group ? GLYPH[group] : "")
      );
    })
    .join("");

const MODIFIER_CODES = new Set([
  "ShiftLeft",
  "ShiftRight",
  "ControlLeft",
  "ControlRight",
  "AltLeft",
  "AltRight",
  "MetaLeft",
  "MetaRight",
  "CapsLock",
  "Fn",
]);

/** Why a key `chordOf` doesn't bind can't be the key; null for a modifier, which waits for its key. */
export function unbound(code: string): string | null {
  if (MODIFIER_CODES.has(code)) return null;
  if (code === "Tab") return "Tab moves between windows and fields.";
  return "Pick a supported keyboard shortcut or a middle/side mouse button.";
}

const LABELS: Record<string, string> = {
  ArrowLeft: "Left",
  ArrowRight: "Right",
  ArrowUp: "Up",
  ArrowDown: "Down",
  Minus: "-",
  Equal: "=",
  BracketLeft: "[",
  BracketRight: "]",
  Backslash: "\\",
  Semicolon: ";",
  Quote: "'",
  Backquote: "`",
  Comma: ",",
  Period: ".",
  Slash: "/",
  IntlBackslash: "\\",
};
const keyLabel = (code: string) =>
  LABELS[code] ??
  (code.startsWith("Key") ? code.slice(3) : code.startsWith("Digit") ? code.slice(5) : code);

/** "⌥Space", "⌃⌥⇧⌘D", "F6". */
export const chordName = (chord: Chord): string =>
  modifierNames(chord.modifiers) +
  (chord.kind === "modifiers"
    ? ""
    : chord.kind === "mouse"
      ? chord.button === 2
        ? "Middle mouse"
        : `Mouse ${chord.button + 1}`
      : keyLabel(chord.code));

/** The chord as keycaps to draw, one a key: ["⌃", "⌥", "K"]. */
export const chordCaps = (chord: Chord): string[] => [
  ...chord.modifiers.map((each) => modifierNames([each])),
  ...(chord.kind === "modifiers"
    ? []
    : [
        chord.kind === "mouse"
          ? chord.button === 2
            ? "Middle mouse"
            : `Mouse ${chord.button + 1}`
          : keyLabel(chord.code),
      ]),
];

export const dictateName = (key: DictateKey): string => (key === "fn" ? "fn" : chordName(key));

/** The accelerator main holds the chord with, so nothing types it: "Alt+Command+D". */
export const accelerator = (chord: Chord): string =>
  [
    ...chord.modifiers.map((each) => {
      const group = GROUPS.find((name) => each === name || each.startsWith(`${name}_`));
      return (
        (each.endsWith("_left") ? "Left " : each.endsWith("_right") ? "Right " : "") +
        (group ? ACCELERATOR[group] : "")
      );
    }),
    ...(chord.kind === "modifiers"
      ? []
      : [chord.kind === "mouse" ? `Mouse${chord.button}` : keyLabel(chord.code)]),
  ].join("+");

export const systemAccelerator = ({
  chord,
  platform = "darwin",
}: {
  chord: Chord;
  platform?: string;
}): string | null =>
  chord.kind === "mouse" ||
  chord.kind === "modifiers" ||
  chord.modifiers.some((modifier) => modifier.includes("_"))
    ? null
    : platform === "win32"
      ? accelerator(chord).replaceAll("Command", "Super")
      : accelerator(chord);

export const helperChord = ({
  chord,
  platform = "darwin",
}: {
  chord: Chord;
  platform?: string;
}) => {
  if (chord.kind === "modifiers" || chord.kind === "mouse") return chord;
  return {
    keycode: platform === "win32" ? windowsKey(chord.code) : chord.keycode,
    ...(platform === "win32" && {
      scan_code: WINDOWS_SCAN[chord.code],
      extended: extendedKey(chord.code),
    }),
    modifiers: [...chord.modifiers],
  };
};
export const sameChord = (a: DictateKey, b: DictateKey): boolean =>
  a === b || (a !== "fn" && b !== "fn" && chordName(a) === chordName(b));

export const keyNameFor = ({ key, platform }: { key: DictateKey; platform: string }): string =>
  key === "fn"
    ? platform === "linux"
      ? keyNameFor({ key: FN_STAND_IN, platform })
      : pcKeyNames(platform)
        ? "Right Ctrl"
        : "fn"
    : pcKeyNames(platform)
      ? accelerator(key).replaceAll("Control", "Ctrl").replaceAll("Command", logoKey(platform))
      : chordName(key);

export function physicalModifiers({
  codes,
  distinguish,
}: {
  codes: Iterable<string>;
  distinguish: boolean;
}): Modifier[] {
  const names: Record<string, Modifier> = {
    ControlLeft: "control_left",
    ControlRight: "control_right",
    AltLeft: "option_left",
    AltRight: "option_right",
    ShiftLeft: "shift_left",
    ShiftRight: "shift_right",
    MetaLeft: "command_left",
    MetaRight: "command_right",
  };
  const selected = new Set<Modifier>();
  for (const code of codes) {
    const side = names[code];
    if (!side) continue;
    const group = GROUPS.find((name) => side.startsWith(`${name}_`));
    if (distinguish) selected.add(side);
    else if (group) selected.add(group);
  }
  return MODIFIER_ORDER.filter((each) => selected.has(each));
}

/** Whether two bindings can begin in the same physical gesture. Modifier-only prefixes count. */
function overlaps({ a, b }: { a: Chord; b: Chord }): boolean {
  const trigger = (chord: Chord) =>
    chord.kind === "modifiers"
      ? "modifiers"
      : chord.kind === "mouse"
        ? `mouse:${chord.button}`
        : `key:${chord.code}`;
  if (a.kind !== "modifiers" && b.kind !== "modifiers" && trigger(a) !== trigger(b)) return false;
  const accepts = ({ chord, bits, prefix }: { chord: Chord; bits: number; prefix: boolean }) =>
    GROUPS.every((group, at) => {
      const sides = (bits >> (at * 2)) & 3;
      const generic = chord.modifiers.includes(group);
      const left = chord.modifiers.includes(`${group}_left`),
        right = chord.modifiers.includes(`${group}_right`);
      if (!generic && !left && !right) return prefix || sides === 0;
      return generic
        ? sides !== 0
        : prefix
          ? (sides & ((left ? 1 : 0) | (right ? 2 : 0))) === ((left ? 1 : 0) | (right ? 2 : 0))
          : sides === ((left ? 1 : 0) | (right ? 2 : 0));
    });
  for (let bits = 0; bits < 256; bits++) {
    if (
      (accepts({ chord: a, bits, prefix: a.kind === "modifiers" }) &&
        accepts({ chord: b, bits, prefix: false })) ||
      (a.kind === "modifiers" &&
        b.kind === "modifiers" &&
        accepts({ chord: a, bits, prefix: false }) &&
        accepts({ chord: b, bits, prefix: true }))
    )
      return true;
  }
  return false;
}

// Chords macOS takes before any app sees them (old Atlas ADR-352): register() takes them, and
// the press never comes.
const MACOS_KEEPS = [
  "⌘Space",
  "⌃Space",
  "⌥⌘Space",
  "⌃⌥Space",
  "⌃⌘Space",
  "⌥⌘D",
  "⇧⌘3",
  "⇧⌘4",
  "⇧⌘5",
];
// ⌃ with these letters moves or edits text in every text field (Emacs keys).
const EDITING_LETTERS = new Set([..."ABDEFHKLNOPTVY"]);

/** Why `chord` can't be the key `which`, given the other key; null when it can. */
export function refusal({
  chord,
  which,
  other,
  platform = "darwin",
}: {
  chord: Chord;
  which: KeyName;
  other: DictateKey;
  platform?: string;
}): string | null {
  if (sameChord(chord, other === "fn" && !keysHold(platform) ? FN_STAND_IN : other))
    return `That is the ${which === "dictate" ? "Talk to Atlas" : "Dictate"} key (${keyNameFor({ key: other, platform: platform })}).`;
  const otherChord: Chord | null =
    other === "fn"
      ? platform === "win32"
        ? { kind: "modifiers", modifiers: ["control_right"] }
        : null
      : other;
  if (otherChord && overlaps({ a: chord, b: otherChord }))
    return "That overlaps the other voice key. Pick a different combination.";
  if (platform === "win32" && chord.kind === "mouse" && chord.button > 4)
    return "Windows exposes the middle and two side mouse buttons. Pick one of those.";
  if (chord.kind === "modifiers" || chord.kind === "mouse") return null;
  if (chord.code === "Tab") return "Tab moves between windows and fields.";
  const name = keyNameFor({ key: chord, platform });
  const held = new Set(
    GROUPS.filter((group) =>
      chord.modifiers.some((modifier) => modifier === group || modifier.startsWith(`${group}_`)),
    ),
  );
  const letter = chord.code.startsWith("Key") ? chord.code.slice(3) : null;
  const genericName = chordName({ ...chord, modifiers: [...held] });
  if (platform === "darwin" && MACOS_KEEPS.includes(genericName))
    return "macOS keeps that combo for itself.";
  if (
    platform === "win32" &&
    ((held.has("command") && !held.has("option") && !held.has("control")) ||
      (held.has("option") && chord.code === "F4") ||
      (held.has("control") && held.has("option") && chord.code === "Delete"))
  )
    return "Windows keeps that combo for itself.";
  const fKey = /^F\d+$/.test(chord.code);
  if (!fKey && !held.has("command") && !held.has("option") && !held.has("control"))
    return pcKeyNames(platform)
      ? `Pick an F-key alone, or hold Ctrl, Alt or ${platform === "linux" ? "Super" : "Windows"} with that key, so typing never sets it off.`
      : "Pick an F-key alone, or hold ⌘, ⌃ or ⌥ with that key, so typing never sets it off.";
  if (letter && chord.modifiers.join() === "control" && EDITING_LETTERS.has(letter))
    return `${name} moves or edits text when you type.`;
  if (!fKey && held.has("command") && !held.has("option") && !held.has("control"))
    return pcKeyNames(platform)
      ? `${logoKey(platform)} with a letter is a shortcut the system already uses. Add Alt, or pick another combo.`
      : "⌘ with a letter is a shortcut every app already uses (copy, paste, save…). Add ⌥, or pick another combo.";
  return null;
}
